// Per-client budgets shared by Worker isolates in the same Cloudflare location.
// Keep limit keys independent of query strings and client-supplied identity headers.
const READ_GROUPS = new Set([
  'launch-sites', 'places', 'placecat', 'placeover', 'obstacles', 'obstacle',
  'courses', 'course', 'recent-additions', 'comments', 'rate', 'fav',
  'diary', 'diaries', 'notices', 'profile', 'waterlevel', 'soyang-travers',
  'imagery-date', 'imagery-date-jobs', 'imagery-analysis-status',
  'img', 'routes', 'routes-preview.png', 'course-preview', 'river-share',
]);
const BULK_GROUPS = new Set(['obstacles', 'obstacle', 'courses', 'course', 'recent-additions', 'launch-sites', 'places', 'placecat', 'placeover']);
const MAX_LOCAL_KEYS = 4096;
const fallback = new Map();
const reported = new Map();

function routeGroup(path) {
  if (/^\/(?:p|c|e|place-map|course-map|course-preview)\//.test(path)) return 'share';
  const route = path.replace(/\/+$/, '').split('/').pop();
  if (route === 'obstacle') return 'obstacles';
  if (route === 'course') return 'courses';
  return READ_GROUPS.has(route) ? route : null;
}

function localLimit(key, threshold) {
  const window = Math.floor(Date.now() / 60000);
  const record = fallback.get(key);
  if (record && record.window === window) {
    if (record.count >= threshold) return false;
    record.count++;
    return true;
  }
  if (fallback.size >= MAX_LOCAL_KEYS) {
    for (const [k, v] of fallback) if (v.window !== window) fallback.delete(k);
    if (fallback.size >= MAX_LOCAL_KEYS) fallback.delete(fallback.keys().next().value);
  }
  fallback.set(key, { window, count: 1 });
  return true;
}

async function allowed(binding, key, threshold) {
  if (binding && typeof binding.limit === 'function') {
    try { return (await binding.limit({ key })).success; } catch { /* Temporary service failure: retain local protection. */ }
  }
  return localLimit(key, threshold);
}

async function reportBlock(env, identifier, group, reason) {
  // Use an account-secret HMAC so raw addresses, user IDs, query strings and tokens never enter logs.
  const minute = Math.floor(Date.now() / 60000);
  const key = `${reason}:${group}:${identifier}`;
  if (reported.get(key) === minute) return;
  if (reported.size >= MAX_LOCAL_KEYS) {
    for (const [k, v] of reported) if (v !== minute) reported.delete(k);
    if (reported.size >= MAX_LOCAL_KEYS) return;
  }
  reported.set(key, minute);
  let fingerprint = 'unavailable';
  try {
    if (env.ADMIN_KEY) {
      const hmac = await crypto.subtle.importKey('raw', new TextEncoder().encode(env.ADMIN_KEY), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
      const bytes = await crypto.subtle.sign('HMAC', hmac, new TextEncoder().encode('traffic:' + identifier));
      fingerprint = Array.from(new Uint8Array(bytes).slice(0, 8), b => b.toString(16).padStart(2, '0')).join('');
    }
  } catch { /* A detection event is still useful without the fingerprint. */ }
  console.warn(JSON.stringify({ event: 'canoemap_traffic_blocked', route: group, reason, fingerprint, window: minute }));
}

function blocked(req) {
  return new Response(JSON.stringify({ error: 'rate-limit', retryAfter: 60 }), {
    status: 429,
    headers: {
      'Content-Type': 'application/json', 'Cache-Control': 'no-store', 'Retry-After': '60',
      'Access-Control-Allow-Origin': req.headers.get('Origin') || '*',
      'Access-Control-Allow-Methods': 'GET, HEAD, POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, X-User-Id, X-Auth-Token, X-Admin-Key',
      'Access-Control-Expose-Headers': 'Retry-After', 'Vary': 'Origin',
    },
  });
}

export async function guardDataTraffic(req, env) {
  const group = routeGroup(new URL(req.url).pathname);
  if (!group || !['GET', 'HEAD'].includes(req.method)) return null;
  // CF-Connecting-IP is supplied by Cloudflare, not X-Forwarded-For or Origin.
  const ip = req.headers.get('CF-Connecting-IP');
  if (!ip) return null; // Local worker tests and internal requests have no client IP.
  if (!(await allowed(env.DATA_IP_LIMIT, 'data:' + ip, 180))) {
    await reportBlock(env, ip, group, 'combined-request-rate');
    return blocked(req);
  }
  if (BULK_GROUPS.has(group) || group === 'share' || group === 'waterlevel') {
    if (!(await allowed(env.DATA_ROUTE_LIMIT, `route:${group}:${ip}`, 60))) {
      await reportBlock(env, ip, group, 'route-request-rate');
      return blocked(req);
    }
  }
  return null;
}

// Only call after the existing authentication check succeeds. IP rotation does not reset this budget.
export async function guardMemberLaunchTraffic(req, env, memberFingerprint) {
  if (!(await allowed(env.LAUNCH_MEMBER_LIMIT, 'launch-member:' + memberFingerprint, 30))) {
    await reportBlock(env, memberFingerprint, 'launch-sites', 'member-request-rate');
    return blocked(req);
  }
  return null;
}
