import { accessDay, accessDayWindow } from './access-history.mjs';

const WINDOW_MS = 10 * 60 * 1000;
const DAY_MS = 86400000;
const clean = (v, n) => String(v ?? '').replace(/[\u0000-\u001f]/g, '').slice(0, n);

export function viewTarget(body) {
  const type = body.type;
  const id = clean(body.targetId, 90);
  if (type !== 'course' && type !== 'place') return null;
  if (type === 'course' && !/^(?:k|c)?\d{1,24}$/.test(id)) return null;
  if (type === 'place' && !/^[a-zA-Z0-9_.-]{1,90}$/.test(id)) return null;
  const lat = Number(body.lat), lng = Number(body.lng);
  const point = Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180;
  if (type === 'place' && !point) return null;
  return { type, targetId: id, name: clean(body.name, 160) || (type === 'course' ? '코스' : '런칭/랜딩지'),
    ...(type === 'place' ? { lat, lng } : {}) };
}

// Unique event keys avoid read-modify-write races between concurrent visitors.
// A deterministic ten-minute bucket also makes retries idempotent.
export async function handleViewHistory(req, env, deps) {
  const path = new URL(req.url).pathname;
  if (path !== '/view-event' && path !== '/admin-views') return null;
  const cors = { 'Access-Control-Allow-Origin': req.headers.get('Origin') || '',
    'Access-Control-Allow-Methods': 'POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type', Vary: 'Origin' };
  const J = (body, status = 200) => new Response(JSON.stringify(body), { status,
    headers: { ...cors, 'Content-Type': 'application/json', 'Cache-Control': 'private, no-store' } });
  if (!deps.allowed(req, env)) return J({ ok: false }, 403);
  if (req.method === 'OPTIONS') return new Response(null, { headers: cors });
  if (req.method !== 'POST') return J({ ok: false }, 405);
  const ip = req.headers.get('CF-Connecting-IP') || '0';
  if (await deps.rateLimited(env, path, ip, path === '/view-event' ? 120 : 240)) return J({ ok: false }, 429);
  let b;
  try { const raw = await req.text(); if (raw.length > 4096) return J({ ok: false }, 413); b = JSON.parse(raw); }
  catch { return J({ ok: false }, 400); }
  if (!b || typeof b !== 'object') return J({ ok: false }, 400);
  const KV = env.PLACES;
  if (!KV || !env.ADMIN_KEY) return J({ ok: false }, 503);
  if (path === '/admin-views') {
    if (!deps.safeEqual(String(b.key || ''), String(env.ADMIN_KEY))) return J({ ok: false }, 403);
    const window = accessDayWindow(b.day);
    if (!window) return J({ ok: false, error: 'invalid-day' }, 400);
    const prefix = `view-event:${b.day}:`;
    try {
      const page = await KV.list({ prefix, limit: b.summary === true ? 40 : 20, ...(typeof b.cursor === 'string' && b.cursor ? { cursor: b.cursor.slice(0, 2048) } : {}) });
      const rows = await Promise.all(page.keys.map(async ({ name }) => {
        const raw = await KV.get(name); return raw ? JSON.parse(raw) : null;
      }));
      // Ranking scans never look up member profiles or expose stored member keys.
      if (b.summary === true) return J({ ok: true, day: b.day, today: window.today, oldest: window.oldest,
        items: rows.filter(Boolean).map(({ type, targetId, name, at, visitorId, lat, lng }) =>
          ({ type, targetId, name, at, visitorId, ...(type === 'place' ? { lat, lng } : {}) })),
        cursor: page.list_complete ? '' : page.cursor });
      const memberKeys = [...new Set(rows.filter(Boolean).map(row => row.memberKey).filter(key => /^member:[a-f0-9]{32}$/.test(key || '')))];
      const members = await Promise.all(memberKeys.map(async key => { try { return JSON.parse(await KV.get(key)); } catch { return null; } }));
      const names = new Map(members.filter(m => m && deps.active(m)).map(m => [m.memberId, m.nick]));
      return J({ ok: true, day: b.day, today: window.today, oldest: window.oldest,
        items: rows.filter(Boolean).map(({ memberKey, ...row }) => ({ ...row, nick: names.get(row.memberId) || '' })).sort((a, b) => b.at - a.at), cursor: page.list_complete ? '' : page.cursor });
    } catch { return J({ ok: false, error: 'read-failed' }, 503); }
  }
  const target = viewTarget(b);
  if (!target || !/^[a-zA-Z0-9-]{16,80}$/.test(String(b.visitorId || ''))) return J({ ok: false }, 400);
  let member = null;
  if (b.id || b.tok) {
    if (!/^\d+$/.test(String(b.id || '')) || !await deps.tokenOk(env, String(b.id), b.tok)) return J({ ok: false }, 401);
    member = await deps.memberGet(env, String(b.id));
    if (!deps.active(member)) return J({ ok: false }, 403);
  }
  const visitorId = member ? `m:${member.memberId}` : `a:${(await deps.hmac(env.ADMIN_KEY, 'view-visitor|' + b.visitorId)).slice(0, 24)}`;
  const at = Date.now(), day = accessDay(at), bucket = Math.floor(at / WINDOW_MS);
  const digest = (await deps.hmac(env.ADMIN_KEY, `${visitorId}|${target.type}|${target.targetId}|${bucket}`)).slice(0, 32);
  const reverse = String(9999999999 - bucket).padStart(10, '0');
  const row = { ...target, at, visitorId,
    memberId: member ? member.memberId : '', ...(member ? { memberKey: await deps.memberKey(env, String(b.id)) } : {}), device: b.device === 'mobile' ? 'mobile' : 'pc' };
  // Keep the entire oldest selectable KST day, then expire automatically.
  const expiration = Math.ceil((accessDayWindow(day, at).end + 30 * DAY_MS) / 1000);
  try { await KV.put(`view-event:${day}:${reverse}:${digest}`, JSON.stringify(row), { expiration }); }
  catch { return J({ ok: false, error: 'write-failed' }, 503); }
  return J({ ok: true });
}
