import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import worker from '../workers/auth-worker.js';

const secret = 'facility-test-secret', uid = 'facility-test-member';
const hmac = value => createHmac('sha256', secret).update(value).digest('hex');
const exp = Math.floor(Date.now() / 1000) + 3600;
const tok = `mc2.${exp}.${hmac(`mc2|${uid}|${exp}`).slice(0, 32)}`;
const data = new Map([
  [`member:${hmac(`member-key|${uid}`).slice(0, 32)}`, JSON.stringify({ status: 'active', nick: '회원', memberId: 'facility-member' })],
  ['launch_sites_v1', JSON.stringify([
    { id: 'verified', name: '시설 확인', cat: 'canoe', lat: 37, lng: 127, memo: '기존 메모' },
    { id: 'moved', name: '변경된 지점', cat: 'canoe', lat: 37.001, lng: 127 },
    { id: 'candidate', name: '후보지', cat: 'candidate', lat: 37, lng: 127 },
    { id: 'none', name: '자료 없음', cat: 'canoe', lat: 37, lng: 127 },
  ])],
]);
const KV = { get: async key => data.get(key) ?? null, put: async (key, val) => data.set(key, val) };
const env = { ADMIN_KEY: secret, SITE_URL: 'https://canoe.crowdbase.kr/', PLACES: KV };
const url = 'https://mycanoe-map.kohoon0140.workers.dev/launch-sites';
const headers = { Origin: 'https://canoe.crowdbase.kr', 'X-User-Id': uid, 'X-Auth-Token': tok };
const request = params => worker.fetch(new Request(url + params, { headers }), env, { waitUntil() {} });
const fact = { type: 'parking', name: '공식 주차장', verification: 'official_location_and_satellite_confirmed', sources: ['https://example.com/parking'], straight_line_m: 76, carry_distance_m: 76, access_status: 'confirmed', display_note: '실제 운반거리 미확인' };
const entry = place_id => ({ place_id, launch_coordinates: { lat: 37, lng: 127 }, facts: [fact, { ...fact, verification: 'candidate_only' }, { ...fact, sources: ['javascript:alert(1)'] }] });
const snapshot = { schema_version: 1, status: 'published_verified_facts', places: { verified: entry('verified'), moved: entry('moved'), candidate: entry('candidate') } };
data.set('launch_facilities_v1', JSON.stringify(snapshot));
assert.equal((await worker.fetch(new Request(url + '?id=verified', { headers: { Origin: headers.Origin } }), env, { waitUntil() {} })).status, 401);
const verified = (await (await request('?id=verified')).json()).items[0];
assert.equal(verified.memo, '기존 메모');
assert.equal(verified.facilities.length, 1);
assert.equal(verified.facilities[0].name, fact.name);
assert.equal(verified.facilities[0].carry_distance_m, undefined);
assert.equal(verified.facilities[0].straight_line_m, undefined);
assert.equal(verified.facilities[0].access_status, 'unverified');
assert.equal((await (await request('?id=moved')).json()).items[0].facilities, undefined);
assert.equal((await (await request('?id=none')).json()).items[0].facilities, undefined);
assert.equal((await (await request('?id=candidate')).json()).items.length, 0);
const all = (await (await request('?bbox=126.9,36.9,127.1,37.1')).json()).items;
assert.equal(all.filter(x => x.facilities).length, 1);
assert.equal((await (await request('?q=시설확인')).json()).items[0].facilities.length, 1);
data.set('launch_facilities_v1', JSON.stringify({ ...snapshot, status: 'staged_for_linked_place_display' }));
assert.equal((await (await request('?id=verified')).json()).items[0].facilities, undefined);
console.log('Verified launch facilities, authorization, no unverified distances, current position binding: ok');
