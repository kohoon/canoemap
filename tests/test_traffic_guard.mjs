import assert from 'node:assert/strict';
import { guardDataTraffic, guardMemberLaunchTraffic } from '../workers/traffic-guard.mjs';
import worker from '../workers/auth-worker.js';

function binding(max) {
  const counts = new Map();
  return { counts, async limit({ key }) {
    const count = (counts.get(key) || 0) + 1;
    counts.set(key, count);
    return { success: count <= max };
  } };
}
const env = { ADMIN_KEY: 'unit-test-secret', DATA_IP_LIMIT: binding(3), DATA_ROUTE_LIMIT: binding(2), LAUNCH_MEMBER_LIMIT: binding(2) };
const request = (path, ip = '192.0.2.1', method = 'GET') => new Request('https://example.test' + path, { method, headers: { 'CF-Connecting-IP': ip, Origin: 'https://canoe.crowdbase.kr', 'X-Forwarded-For': '203.0.113.1' } });
const events = [];
const previousWarn = console.warn;
console.warn = value => events.push(JSON.parse(value));
try {
  assert.equal(await guardDataTraffic(request('/obstacles?q=one'), env), null);
  assert.equal(await guardDataTraffic(request('/obstacle?q=two'), env), null);
  const routeLimited = await guardDataTraffic(request('/obstacles?q=three'), env);
  assert.equal(routeLimited.status, 429);
  assert.equal(routeLimited.headers.get('Retry-After'), '60');
  assert.equal(routeLimited.headers.get('Access-Control-Allow-Origin'), 'https://canoe.crowdbase.kr');
  assert.equal((await guardDataTraffic(request('/courses?shared=123'), env)).status, 429);
  assert.equal(await guardDataTraffic(request('/courses', '192.0.2.2'), env), null);
  assert.equal(await guardDataTraffic(request('/obstacles', '192.0.2.1', 'OPTIONS'), env), null);
  assert.equal(await guardDataTraffic(request('/obstacles', '192.0.2.1', 'POST'), env), null);
  assert.equal(await guardDataTraffic(request('/callback?code=private'), env), null);
  // A blocked worker request cannot perform a costly KV lookup.
  const result = await worker.fetch(request('/obstacles'), { ...env, PLACES: { get() { throw new Error('KV must not be read'); } } }, {});
  assert.equal(result.status, 429);
  assert.equal(await guardMemberLaunchTraffic(request('/launch-sites', '192.0.2.1'), env, 'member-a'), null);
  assert.equal(await guardMemberLaunchTraffic(request('/launch-sites', '192.0.2.2'), env, 'member-a'), null);
  assert.equal((await guardMemberLaunchTraffic(request('/launch-sites', '192.0.2.3'), env, 'member-a')).status, 429);
  assert.equal(await guardMemberLaunchTraffic(request('/launch-sites', '192.0.2.1'), env, 'member-b'), null);
  assert.ok(events.some(x => x.reason === 'member-request-rate'));
  assert.ok(events.some(x => x.reason === 'route-request-rate'));
  assert.ok(events.every(x => x.event === 'canoemap_traffic_blocked' && !JSON.stringify(x).includes('192.0.2.') && !JSON.stringify(x).includes('private')));
  // Binding failure uses the bounded local fallback instead of allowing unlimited reads.
  const failing = { DATA_IP_LIMIT: { async limit() { throw new Error('unavailable'); } } };
  assert.equal(await guardDataTraffic(request('/profile', '192.0.2.4'), failing), null);
} finally {
  console.warn = previousWarn;
}
console.log('Traffic guard: shared route/IP budgets, member rotation, pre-KV block, privacy-safe detection: ok');
