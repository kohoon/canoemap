import { appendVerifiedLaunchFacilities } from './launch-facilities.mjs';
import {notifyWeekendProfile} from './weekend-notification.mjs';
import { normalizeWeekendProfile, weekendProfileIsComplete } from '../assets/weekend/v2/schema.mjs';
export { ImageryAnalysisStore } from './imagery-storage.mjs';
import { handleImageryDate } from './imagery-date.mjs';
import { CHANNEL_WELCOME_VERSION } from './channel-welcome-state.mjs';
export { ChannelWelcomeState } from './channel-welcome-state.mjs';
import { notifyNewMember } from './signup-notification.mjs';
import { renderRoutePreview } from './route-preview-png.mjs';
import { placeShareHtml } from './place-share.mjs';
import {
  SESSION_TTL_SECONDS,
  sessionExpiryIsValid,
  TERMS_VERSION,
  PRIVACY_VERSION,
  memberRecordIsActive,
  memberProfile,
  normalizeLegendPrefs,
  normalizeCourseHiddenIds,
  ONBOARDING_VERSION,
  NICK_CHANGE_INTERVAL_MS,
  publicMemberSummary,
} from "./member-security.mjs";
import { parseCombinedRefs, combinedPreviewRecords, combinedPreviewVersion, combinedPreviewImage, combinedPreviewContext, combinedShareHtml } from "./combined-preview.mjs";
import { measureShareId, normalizeMeasureShare } from "./measure-share.mjs";
import { normalizeRiverShare, riverShareHtml, riverShareId } from "./river-share.mjs";
import { MEASURE_SHARE_CORRECTIONS } from "./measure-share-corrections.mjs";
import { coursePreviewKey, courseShareHtml, normalizeCourseShareId } from "./course-share.mjs";
import { applyCourseCorrection, coursePreviewVersionIsCurrent } from "./course-corrections.mjs";
import { EXPEDITIONS, EXPEDITION_STICKERS, expeditionNumber, normalizeExpedition, isSoyangTraverseCourse } from "./expedition.mjs";
import { STATIC_COURSE_SHARE } from "./static-course-share.mjs";
import { accessDayWindow, appendMemberAccess, dailyMemberAccess, groupMemberAccess } from "./access-history.mjs";
import { handleViewHistory } from "./view-history.mjs";
import { handleDiaryApi } from "./diary-api.mjs";

// 배포에 포함된 전체 경로 JPEG. KV 미리보기가 없는 기존 공개 코스의 공유 카드에 사용한다.
const BUNDLED_COURSE_PREVIEW_IDS = new Set([
  ...Object.keys(STATIC_COURSE_SHARE),
  "k1782028261325", "k1790337080336", "k1789437978827", "k1783312681276",
]);
const BUNDLED_COURSE_PREVIEW_VERSION = "20261014-map1";
function _bundledCoursePreviewUrl(site, id) {
  return new URL("assets/course-previews/" + id + ".jpg?v=" + BUNDLED_COURSE_PREVIEW_VERSION, site).toString();
}

/**
 * Cloudflare Worker — 카카오 로그인 OAuth 콜백.
 * 정적 사이트는 토큰 교환을 직접 못 하므로 이 Worker가 대신 처리한다.
 *
 * 동작:
 *   1) 사용자가 Worker URL 로 들어오면 → 카카오 인증 페이지로 리다이렉트
 *   2) 카카오가 ?code= 로 다시 Worker 로 보내면 → 토큰 교환 → 사용자 정보 조회
 *   3) 지도(SITE_URL)로 #login=카카오ID&nick=닉네임 붙여 리다이렉트
 *
 * 배포(대시보드): Workers & Pages → Create → 이 코드 붙여넣기 → Deploy
 * Settings → Variables and Secrets 에 추가:
 *   - Secret  KAKAO_REST_KEY      (카카오 앱 REST API 키)
 *   - Secret  KAKAO_CLIENT_SECRET (카카오 로그인 보안 client_secret; 안 쓰면 생략)
 *   - Variable SITE_URL           (예: https://canoe.crowdbase.kr/)
 * 카카오 개발자센터 Redirect URI 에 "이 Worker 의 URL" 을 등록.
 */
function _hav(a, b) {
  const R = 6371000, toR = Math.PI / 180;
  const dla = (b[0] - a[0]) * toR, dlo = (b[1] - a[1]) * toR, la1 = a[0] * toR, la2 = b[0] * toR;
  const h = Math.sin(dla / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin(dlo / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}
function _trackKm(t, breaks) { const skip = new Set(Array.isArray(breaks) ? breaks.map(Number) : []); let d = 0; for (let i = 1; i < t.length; i++) if (!skip.has(i)) d += _hav(t[i - 1], t[i]); return d / 1000; }

async function _courseShareRecord(env, id) {
  const safeId = normalizeCourseShareId(id), KV = env.PLACES;
  if (!safeId || !KV) return null;
  if (safeId.startsWith("k")) {
    let courses = [];
    try { courses = JSON.parse((await KV.get("courses")) || "[]"); } catch (e) {}
    const foundRaw = (Array.isArray(courses) ? courses : []).find((course) => String(course && course.id) === safeId.slice(1));
    const found = normalizeExpedition(applyCourseCorrection(foundRaw),safeId);
    if (!found) return null;
    return {
      id: safeId,
      name: String(found.name || "카누맵 코스").slice(0, 100),
      km: Number(found.km) || 0,
      owner: String(found.owner || ""),
      updatedAt: Number(found.updatedAt || found.t) || 0,
      static: false,
    };
  }
  const base = STATIC_COURSE_SHARE[safeId];
  if (!base) return null;
  let hidden = [], over = {};
  try { hidden = JSON.parse((await KV.get("course_hidden")) || "[]"); } catch (e) {}
  if ((Array.isArray(hidden) ? hidden : []).some((value) => String(value) === safeId)) return null;
  try { over = JSON.parse((await KV.get("course_over")) || "{}"); } catch (e) {}
  const patch = (over && over[safeId]) || {};
  return {
    id: safeId,
    name: normalizeExpedition({static:true,id:safeId,name:String(patch.name || base.name || "카누맵 코스")},safeId).name.slice(0,100),
    km: Number.isFinite(Number(patch.km)) ? Number(patch.km) : Number(base.km) || 0,
    owner: "admin",
    updatedAt: Number(patch.updatedAt) || 0,
    static: true,
  };
}

async function _expeditionShareRecord(env, round) {
  if (!EXPEDITIONS[round]) return null;
  if (round <= 9) return _courseShareRecord(env, String(round));
  const KV = env.PLACES;
  if (!KV) return null;
  let courses = [];
  try { courses = JSON.parse((await KV.get("courses")) || "[]"); } catch (e) {}
  const matches = (Array.isArray(courses) ? courses : []).filter((course) =>
    expeditionNumber(course, "k" + String(course && course.id)) === round);
  // 같은 회차의 이전 코스가 남아 있으면 가장 최근 등록본을 사용한다.
  matches.sort((a, b) => Number(b.updatedAt || b.t || b.id) - Number(a.updatedAt || a.t || a.id));
  return matches.length ? _courseShareRecord(env, "k" + matches[0].id) : null;
}

function _expeditionImage(site, round) {
  const sticker = EXPEDITION_STICKERS[round];
  if (!sticker) return null;
  return {
    imageUrl: new URL("assets/expedition/expedition_" + String(round).padStart(2, "0") + "." + sticker[0], site).toString(),
    imageType: sticker[0] === "png" ? "image/png" : "image/jpeg",
    imageWidth: sticker[1], imageHeight: sticker[2],
  };
}

async function _coursePreviewRecord(KV, id, courseName) {
  if (!KV) return null;
  const key = coursePreviewKey(id);
  if (!key) return null;
  try {
    const parsed = JSON.parse((await KV.get(key)) || "null");
    if (!parsed || !/^[A-Za-z0-9+/=]+$/.test(String(parsed.b64 || ""))) return null;
    if (!coursePreviewVersionIsCurrent(id, parsed.v)) return null;
    if (/^(?:마이카누 )?엑스페디션 #[0-9]+ · /.test(courseName || "") && parsed.name !== courseName) return null;
    return { b64: String(parsed.b64), v: String(parsed.v || "0").replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 32) || "0" };
  } catch (e) { return null; }
}

// ---- 신원 서명 토큰(HMAC) — 클라이언트 자기신고 uid 스푸핑 방지 ----
// 로그인 콜백에서 발급(#login=...&tok=...) → 쓰기 API가 검증. 비밀키는 ADMIN_KEY 재사용(서버 전용).
async function _hmacHex(msg, secret) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(String(secret)),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(String(msg)));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
function _safeEqual(a, b) {
  a = String(a || ""); b = String(b || "");
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
async function _tokFor(env, uid, now = Date.now()) {
  if (!env.ADMIN_KEY || !uid) return "";
  const exp = Math.floor(now / 1000) + SESSION_TTL_SECONDS;
  const sig = (await _hmacHex("mc2|" + uid + "|" + exp, env.ADMIN_KEY)).slice(0, 32);
  return "mc2." + exp + "." + sig;
}
async function _tokOk(env, uid, tok, now = Date.now()) {
  if (!env.ADMIN_KEY) return false;     // 비밀키 누락은 보안 오류: fail closed
  if (!uid || !tok) return false;
  const m = String(tok).match(/^mc2\.([0-9]{10})\.([0-9a-f]{32})$/);
  if (!m) return false;
  const exp = Number(m[1]), nowSec = Math.floor(now / 1000);
  if (!sessionExpiryIsValid(exp, nowSec)) return false;
  const expected = (await _hmacHex("mc2|" + uid + "|" + exp, env.ADMIN_KEY)).slice(0, 32);
  return _safeEqual(expected, m[2]);
}
async function _uidHash(env, uid) {    // 공개 응답용 가명(원 uid 비노출)
  return (await _hmacHex("uh|" + uid, env.ADMIN_KEY || "x")).slice(0, 10);
}
async function _memberStorageKey(env, uid) {
  if (!env.ADMIN_KEY || !uid) return "";
  return "member:" + (await _hmacHex("member-key|" + uid, env.ADMIN_KEY)).slice(0, 32);
}
async function _memberId(env, uid) {
  return (await _hmacHex("member-id|" + uid, env.ADMIN_KEY)).slice(0, 16);
}
async function _memberGet(env, uid) {
  const KV = env.PLACES, key = await _memberStorageKey(env, uid);
  if (!KV || !key) return null;
  try { return JSON.parse((await KV.get(key)) || "null"); } catch (e) { return null; }
}
async function _memberPut(env, uid, member) {
  const key = await _memberStorageKey(env, uid);
  if (!env.PLACES || !key) throw new Error("member-store-unavailable");
  await env.PLACES.put(key, JSON.stringify(member));
}
async function _memberOk(env, uid, tok) {
  if (!(await _tokOk(env, uid, tok))) return false;
  return memberRecordIsActive(await _memberGet(env, uid));
}
async function _recordMemberAccess(env, uid, type, dev, member) {
  const current = member || await _memberGet(env, uid);
  if (!memberRecordIsActive(current)) return false;
  const now = Date.now(), isLogin = type === "login";
  const logType = isLogin ? "login" : (type === "paddling_visit" ? "paddling_visit" : "visit");
  current.loginCount = Math.max(0, Number(current.loginCount) || 0) + (isLogin ? 1 : 0);
  current.visitCount = Math.max(0, Number(current.visitCount) || 0) + (isLogin ? 0 : 1);
  current.lastAt = now;
  current[isLogin ? "lastLoginAt" : "lastVisitAt"] = now;
  current.lastAccessType = logType;
  current.lastDevice = dev === "모바일" ? "mobile" : "pc";
  current.updatedAt = now;
  appendMemberAccess(current, now, logType, current.lastDevice);
  await _memberPut(env, uid, current);
  if (env.LOG_WEBHOOK) {
    await fetch(env.LOG_WEBHOOK, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: current.memberId, nick: current.nick, type: logType, dev: dev === "모바일" ? "모바일" : "PC" }),
    }).catch(() => {});
  }
  return true;
}
// 허용 Origin(우리 사이트)만 — 비브라우저 클라이언트는 Origin 위조 가능하나 캐주얼 남용 차단
function _allowedOrigin(req, env) {
  const o = req.headers.get("Origin") || "";
  if (!o) return true;   // 동일 출처/비-CORS(이미지 src 등) 허용
  const site = (env.SITE_URL || "https://canoe.crowdbase.kr/").replace(/\/$/, ""), tour = (env.TOUR_URL || "https://tour.crowdbase.kr/").replace(/\/$/, "");
  try { const oh = new URL(o).host; return oh === new URL(site).host || oh === new URL(tour).host || oh === "localhost" || oh.startsWith("localhost:") || oh === "127.0.0.1"; }
  catch (e) { return false; }
}
// 단순 속도 제한(Worker isolate 메모리, 분 단위) — KV 쓰기 한도를 소모하지 않는다.
// isolate별 제한이라 절대적 방어선은 아니며, 인증·bbox·응답 상한과 함께 대량 수집 비용을 높이는 용도다.
const _rateBuckets = new Map();
async function _rateLimited(env, bucket, ip, max) {
  const minute = Math.floor(Date.now() / 60000);
  const k = "rl_" + bucket + "_" + ip + "_" + minute;
  const n = _rateBuckets.get(k) || 0;
  if (n >= max) return true;
  _rateBuckets.set(k, n + 1);
  if (_rateBuckets.size > 2000) for (const key of _rateBuckets.keys()) if (!key.endsWith("_" + minute)) _rateBuckets.delete(key);
  return false;
}
async function _cacheJson(ctx, key, build, ttl = 60) {
  const cache = caches.default;
  const ck = new Request(key, { method: "GET" });
  const hit = await cache.match(ck);
  if (hit) return hit;
  const resp = await build();
  if (resp && resp.status === 200) ctx.waitUntil(cache.put(ck, resp.clone()));
  return resp;
}

function _publicComments(obj, viewerId = "") {
  const list = Array.isArray(obj && obj.list) ? obj.list : [];
  return {
    admin: String((obj && obj.admin) || ""),
    name: String((obj && obj.name) || ""),
    list: list.filter((comment) => comment && typeof comment === "object").map(({ ownerId, ...comment }) => ({
      ...comment,
      mine: !!viewerId && !!ownerId && _safeEqual(ownerId, viewerId),
    })),
  };
}

function _launchCat(v, name) {
  if (v === "spot" || v === "명소") return "spot";
  if (v === "candidate" || v === "런칭/랜딩 후보지") return "candidate";
  return "canoe";
}
function _courseWaterValue(value) { return ["flat", "flowing", "rapid"].includes(String(value || "")) ? String(value) : ""; }
function _courseTravelValue(value) { return ["roundtrip", "downriver", "traverse"].includes(String(value || "")) ? String(value) : ""; }
function _courseSegmentValue(segment) {
  const value = {
    name: String((segment && segment.name) || "구간").slice(0, 30),
    km: Number(segment && segment.km) || 0,
    mode: String((segment && segment.mode) || "").slice(0, 12),
    waypointName: String((segment && segment.waypointName) || "").trim().slice(0, 40),
  };
  const end = segment && segment.end;
  if (Array.isArray(end) && end.length === 2) {
    const lat = Number(end[0]), lng = Number(end[1]);
    if (Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180) value.end = [lat, lng];
  }
  return value;
}
async function _recentAdditions(KV, seen = new Set(), limit = 4) {
  const now = Date.now(), cutoff = now - 7 * 24 * 60 * 60 * 1000;
  const withinWeek = (t) => Number.isSafeInteger(t) && t >= cutoff && t <= now;
  let storedCourses = [], placeOverrides = {}, syncedPlaces = [], syncedRecent = {};
  try { storedCourses = JSON.parse((await KV.get("courses")) || "[]"); } catch (e) {}
  try { placeOverrides = JSON.parse((await KV.get("placeover")) || "{}"); } catch (e) {}
  try { syncedPlaces = JSON.parse((await KV.get("launch_sites_v1")) || "[]"); } catch (e) {}
  try { syncedRecent = JSON.parse((await KV.get("launch_recent_v1")) || "{}"); } catch (e) {}
  const recentByRound = new Map(), recentPicks = [];
  for (const raw of Array.isArray(storedCourses) ? storedCourses : []) {
    if (!raw || String(raw.owner || "") !== "admin") continue;
    const course = normalizeExpedition(applyCourseCorrection(raw), "k" + raw.id);
    const round = expeditionNumber(course, "k" + raw.id);
    const t = Number(raw.t || raw.createdAt || raw.id);
    if (!withinWeek(t) || !Array.isArray(course.coords) || course.coords.length < 2) continue;
    if (!round) {
      if (/^번버리(?: 픽|Pick)(?=\s|$)/.test(String(course.name || "")))
        recentPicks.push({ id: "k" + raw.id, name: String(course.name).slice(0, 100), km: Number(course.km) || 0, t });
      continue;
    }
    const previous = recentByRound.get(round);
    if (!previous || Number(raw.updatedAt || t) > previous.versionAt)
      recentByRound.set(round, { id: "k" + raw.id, name: String(course.name || "코스").slice(0, 100), km: Number(course.km) || 0, t, versionAt: Number(raw.updatedAt || t) });
  }
  const courses = [...recentByRound.values(), ...recentPicks].filter((item) => !seen.has("course:" + item.id)).sort((a, b) => b.t - a.t).slice(0, limit)
    .map(({ id, name, km, t }) => ({ id, name, km, t }));
  const overridePlaces = Object.entries(placeOverrides && typeof placeOverrides === "object" ? placeOverrides : {})
    .flatMap(([id, p]) => {
      if (!p || !p.new || p.del || _launchCat(p.cat, p.name) !== "canoe" || !isFinite(Number(p.lat)) || !isFinite(Number(p.lng))) return [];
      const t = Number(p.createdAt || (/^u\d{13}$/.test(id) ? id.slice(1) : 0));
      if (!withinWeek(t) || !String(p.name || "").trim()) return [];
      return [{ id: String(id).slice(0, 30), name: String(p.name).slice(0, 100), t }];
    });
  const syncedById = new Map((Array.isArray(syncedPlaces) ? syncedPlaces : []).filter((p) => p && p.id != null).map((p) => [String(p.id), p]));
  const basePlaces = Object.entries(syncedRecent && typeof syncedRecent === "object" ? syncedRecent : {}).flatMap(([id, timestamp]) => {
    const raw = syncedById.get(id), over = placeOverrides[id] || {};
    if (!raw || over.del || _launchCat(over.cat || raw.cat, over.name || raw.name) !== "canoe") return [];
    const lat = Number(over.lat != null ? over.lat : raw.lat), lng = Number(over.lng != null ? over.lng : raw.lng);
    const name = String(over.name != null ? over.name : raw.name || "").trim();
    const t = Number(timestamp);
    if (!isFinite(lat) || !isFinite(lng) || !name || !withinWeek(t)) return [];
    return [{ id: id.slice(0, 30), name: name.slice(0, 100), t }];
  });
  const places = [...new Map([...basePlaces, ...overridePlaces].map((item) => [item.id, item])).values()]
    .filter((item) => !seen.has("place:" + item.id)).sort((a, b) => b.t - a.t).slice(0, limit);
  return { courses, places };
}
async function _launchAll(KV, includeCandidates) {
  let base = [], over = {}, cats = {}, legacy = [];
  try { base = JSON.parse((await KV.get("launch_sites_v1")) || "[]"); } catch (e) {}
  try { over = JSON.parse((await KV.get("placeover")) || "{}"); } catch (e) {}
  try { cats = JSON.parse((await KV.get("placecat")) || "{}"); } catch (e) {}
  try { legacy = JSON.parse((await KV.get("places")) || "[]"); } catch (e) {}
  const out = [], seen = new Set();
  for (const raw of Array.isArray(base) ? base : []) {
    const id = String(raw.id || "").slice(0, 30), o = over[id] || {};
    if (!id || o.del) continue;
    const lat = Number(o.lat != null ? o.lat : raw.lat), lng = Number(o.lng != null ? o.lng : raw.lng);
    const name = String(o.name != null ? o.name : raw.name || "").slice(0, 100);
    const cat = _launchCat(o.cat || cats[id] || raw.cat, name);
    if (!isFinite(lat) || !isFinite(lng) || (!includeCandidates && cat === "candidate")) continue;
    out.push({ id, name, memo: String(o.memo != null ? o.memo : raw.memo || "").slice(0, 800), lat, lng, cat,
      rv: !!raw.rv, rvline: Array.isArray(raw.rvline) ? raw.rvline.slice(0, 400) : null });
    seen.add(id);
  }
  for (const [id0, o] of Object.entries(over)) {
    const id = String(id0).slice(0, 30); if (seen.has(id) || !o || !o.new || o.del) continue;
    const lat = Number(o.lat), lng = Number(o.lng), cat = _launchCat(o.cat, o.name);
    if (!isFinite(lat) || !isFinite(lng) || (!includeCandidates && cat === "candidate")) continue;
    out.push({ id, name: String(o.name || "").slice(0, 100), memo: String(o.memo || "").slice(0, 800), lat, lng, cat, rv: false, rvline: null });
    seen.add(id);
  }
  for (let i = 0; i < (Array.isArray(legacy) ? legacy : []).length; i++) {
    const x = legacy[i] || {}, id = "legacy" + i; if (seen.has(id)) continue;
    const lat = Number(x.lat), lng = Number(x.lng), cat = _launchCat(x.cat, x.name);
    if (!isFinite(lat) || !isFinite(lng) || (!includeCandidates && cat === "candidate")) continue;
    out.push({ id, name: String(x.name || "").slice(0, 100), memo: String(x.memo || "").slice(0, 800), lat, lng, cat, rv: false, rvline: null });
  }
  return out;
}

// 카카오 로컬 키워드 검색 결과에서 등록 이름·좌표와 충분히 가까운 장소만 자동 연결한다.
// 유사 이름은 식당/카페만 허용하되, 정확히 같은 이름이 250m 이내면 카카오의 업종 분류가 달라도 연결한다.
function _kakaoPlaceName(v) {
  return String(v || "").normalize("NFKC").toLowerCase().replace(/\([^)]*\)/g, "").replace(/[^0-9a-z가-힣]/g, "");
}
function _kakaoNameDice(a, b) {
  if (a === b) return 1;
  if (a.length < 2 || b.length < 2) return 0;
  const counts = new Map();
  for (let i = 0; i < a.length - 1; i++) { const g = a.slice(i, i + 2); counts.set(g, (counts.get(g) || 0) + 1); }
  let hit = 0;
  for (let i = 0; i < b.length - 1; i++) { const g = b.slice(i, i + 2), n = counts.get(g) || 0; if (n) { hit++; counts.set(g, n - 1); } }
  return 2 * hit / (a.length + b.length - 2);
}
async function _matchKakaoPlace(env, name, lat, lng) {
  const wanted = _kakaoPlaceName(name), y = Number(lat), x = Number(lng);
  if (!env.KAKAO_REST_KEY || wanted.length < 3 || !isFinite(y) || !isFinite(x)) return null;
  const qs = new URLSearchParams({ query: String(name).slice(0, 40), x: String(x), y: String(y), radius: "3000", size: "10", sort: "distance" });
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 4500);
  try {
    const r = await fetch("https://dapi.kakao.com/v2/local/search/keyword.json?" + qs, {
      headers: { Authorization: "KakaoAK " + env.KAKAO_REST_KEY }, signal: ctl.signal,
    });
    if (!r.ok) return null;
    const data = await r.json(), docs = Array.isArray(data.documents) ? data.documents : [];
    let best = null;
    for (const d of docs) {
      const got = _kakaoPlaceName(d.place_name), distance = Number(d.distance);
      const food = d.category_group_code === "FD6" || d.category_group_code === "CE7" || String(d.category_name || "").includes("음식점");
      const exact = wanted === got;
      if (!got || (!food && !exact) || !isFinite(distance) || distance > 3000) continue;
      if (!food && distance > 250) continue;
      const shorter = Math.min(wanted.length, got.length), longer = Math.max(wanted.length, got.length);
      const contains = shorter >= 3 && (wanted.includes(got) || got.includes(wanted));
      const dice = _kakaoNameDice(wanted, got);
      let nameScore = exact ? 100 : (contains ? 82 + 10 * shorter / longer : dice * 80);
      if (nameScore < 66 || (!exact && distance > 1500)) continue;
      const score = nameScore - Math.min(distance / 200, 12);
      if (!best || score > best.score) best = { score, d, distance };
    }
    if (!best) return null;
    const detailUrl = String(best.d.place_url || "").replace(/^http:/, "https:");
    if (!/^https:\/\/place\.map\.kakao\.com\/[0-9]+(?:[/?#].*)?$/.test(detailUrl)) return null;
    return {
      kakaoUrl: detailUrl.slice(0, 500), kakaoPlaceId: String(best.d.id || "").slice(0, 30),
      kakaoPlaceName: String(best.d.place_name || "").slice(0, 100), kakaoMatchDistance: best.distance,
      kakaoMatchedAt: Date.now(),
    };
  } catch (e) { return null; }
  finally { clearTimeout(timer); }
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const viewResponse = await handleViewHistory(req, env, {
      allowed: _allowedOrigin, rateLimited: _rateLimited, safeEqual: _safeEqual,
      tokenOk: _tokOk, memberGet: _memberGet, active: memberRecordIsActive,
      memberKey: _memberStorageKey, hmac: (secret, value) => _hmacHex(value, secret),
    });
    if (viewResponse) return viewResponse;
    const imageryResponse=await handleImageryDate(req,env,{allowed:_allowedOrigin,rateLimited:_rateLimited,safeEqual:_safeEqual});
    if(imageryResponse)return imageryResponse;
    const REDIRECT = url.origin + url.pathname;   // = 카카오에 등록할 Redirect URI
    const code = url.searchParams.get("code");
    const back = (() => {
      const raw = url.searchParams.get("back") || url.searchParams.get("state") || "";
      if (!raw) return "";
      try {
        const u = new URL(raw, env.SITE_URL || "https://canoe.crowdbase.kr/");
        const site = new URL(env.SITE_URL || "https://canoe.crowdbase.kr/"), tour = new URL(env.TOUR_URL || "https://tour.crowdbase.kr/");
        const isLocal = (u.protocol === "http:" || u.protocol === "https:") && (u.hostname === "localhost" || u.hostname === "127.0.0.1");
        if (isLocal) return u.origin + u.pathname + u.search;
        if (u.origin !== site.origin && u.origin !== tour.origin) return "";
        return u.origin + u.pathname + u.search;
      } catch (e) {
        return "";
      }
    })();

    // B: 쓰기성 POST는 우리 사이트 Origin에서만(타 사이트 브라우저 JS 차단). Origin 없으면 통과(이미지/툴).
    if (req.method === "POST" && !_allowedOrigin(req, env)) {
      return new Response("forbidden-origin", { status: 403, headers: { "Access-Control-Allow-Origin": req.headers.get("Origin") || "*" } });
    }

    // A public card resolves the same existing course/trail references as the map.
    if (url.pathname === "/routes" || url.pathname === "/routes-preview.png") {
      if (req.method !== "GET" && req.method !== "HEAD") return new Response("method", { status: 405 });
      const refs = parseCombinedRefs(url.searchParams.get("routes"));
      if (!refs?.length) return new Response("invalid routes", { status: 400 });
      try {
        const { records, missing } = await combinedPreviewRecords(env, refs);
        if (!records.length) return new Response("routes not found", { status: 404 });
        const version = await combinedPreviewVersion(records, missing);
        if (url.pathname === "/routes-preview.png") {
          if (req.method === "HEAD") return new Response(null, { headers: { "Content-Type": "image/png", "Access-Control-Allow-Origin": "*" } });
          const image = await combinedPreviewImage(env, records, version);
          return new Response(image, { headers: { "Content-Type": "image/png", "Content-Length": String(image.byteLength), "Cache-Control": "public, max-age=300", "Access-Control-Allow-Origin": "*", "ETag": '"' + version + '"' } });
        }
        const site = new URL(env.SITE_URL || "https://canoe.crowdbase.kr/");
        site.searchParams.set("routes", refs.join(","));
        const canonical = new URL("/routes", url.origin);canonical.searchParams.set("routes", refs.join(","));
        const image = new URL("/routes-preview.png", url.origin);image.searchParams.set("routes", refs.join(","));image.searchParams.set("v", version);
        const html = combinedShareHtml({ records, missing, shareUrl: canonical.href, targetUrl: site.href, imageUrl: image.href });
        return new Response(req.method === "HEAD" ? null : html, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "public, max-age=60" } });
      } catch (error) {
        const missing = ["route-not-found", "invalid-route"].includes(error.message);
        return new Response(missing ? "route not found" : "preview unavailable", { status: missing ? 404 : 503, headers: { "Cache-Control": "no-store" } });
      }
    }

    // 물줄기별 지도 이미지가 포함된 공유 카드. 기존 ?river= 링크는 그대로 유지한다.
    const riverShareMatch = url.pathname.match(/^\/r\/(r[0-9a-f]{20})\/?$/);
    if (riverShareMatch && req.method === "GET") {
      const raw = await env.PLACES?.get("river_share:" + riverShareMatch[1]);
      if (!raw) return new Response("river not found", { status: 404, headers: { "Cache-Control": "public, max-age=30" } });
      let record = null; try { record = JSON.parse(raw); } catch (e) {}
      const river = normalizeRiverShare(record);
      if (!river || !record.b64) return new Response("invalid river", { status: 404 });
      const site = new URL(env.SITE_URL || "https://canoe.crowdbase.kr/");
      site.searchParams.set("river", river.name);
      site.searchParams.set("riverAt", river.lat.toFixed(5) + "," + river.lng.toFixed(5));
      const imageUrl = url.origin + "/river-preview/" + riverShareMatch[1] + ".jpg?v=" + encodeURIComponent(record.v || "1");
      return new Response(riverShareHtml({ name: river.name, shareUrl: url.toString(), targetUrl: site.toString(), imageUrl }), {
        headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "public, max-age=60" },
      });
    }
    const riverPreviewMatch = url.pathname.match(/^\/river-preview\/(r[0-9a-f]{20})\.jpg$/);
    if (riverPreviewMatch && req.method === "GET") {
      const raw = await env.PLACES?.get("river_share:" + riverPreviewMatch[1]);
      if (!raw) return new Response("not found", { status: 404 });
      let record = null; try { record = JSON.parse(raw); } catch (e) {}
      if (!record?.b64) return new Response("not found", { status: 404 });
      const bytes = Uint8Array.from(atob(record.b64), (c) => c.charCodeAt(0));
      return new Response(bytes, { headers: {
        "Content-Type": "image/jpeg", "Content-Length": String(bytes.byteLength),
        "Cache-Control": url.searchParams.get("v") === record.v ? "public, max-age=31536000, immutable" : "public, max-age=300",
        "Access-Control-Allow-Origin": "*",
      } });
    }
    if (url.pathname === "/river-share") {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      const J = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return J({ ok: false, error: "method" }, 405);
      if (!env.PLACES) return J({ ok: false, error: "no-store" }, 500);
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "river_share", ip, 12)) return J({ ok: false, error: "rate-limit" }, 429);
      let body = {}; try { body = await req.json(); } catch (e) {}
      const uid = String(body.uid || "").slice(0, 40);
      const adminOk = !!env.ADMIN_KEY && _safeEqual(String(body.adminKey || ""), String(env.ADMIN_KEY));
      const memberOk = !!uid && await _memberOk(env, uid, body.tok);
      if (!adminOk && !memberOk) return J({ ok: false, error: "forbidden" }, 403);
      const river = normalizeRiverShare(body);
      const match = String(body.img || "").match(/^data:image\/jpeg;base64,([A-Za-z0-9+/=]+)$/);
      if (!river || !match || match[1].length < 100 || match[1].length > 950000 || !match[1].startsWith("/9j/")) return J({ ok: false, error: "bad-river" }, 400);
      const id = await riverShareId(river), version = Date.now().toString(36);
      await env.PLACES.put("river_share:" + id, JSON.stringify({ ...river, b64: match[1], v: version }));
      return J({ ok: true, id, url: url.origin + "/r/" + id });
    }

    // Public share cards resolve current records without member cookies or browser uploads.
    const placeCard = url.pathname.match(/^\/p\/([^/]+)\/?$/);
    const placeImage = url.pathname.match(/^\/place-map\/([^/]+)\.png$/);
    const courseImage = url.pathname.match(/^\/course-map\/(k?[0-9]+)\.png$/);
    if (placeCard || placeImage || courseImage) {
      if (!['GET','HEAD'].includes(req.method)) return new Response('method', {status:405});
      const site = new URL(env.SITE_URL || 'https://canoe.crowdbase.kr/');
      let records, place, version;
      if (placeCard || placeImage) {
        let id;try{id=decodeURIComponent((placeCard || placeImage)[1]);}catch{return new Response('bad place', {status:400});}
        place = (await _launchAll(env.PLACES, false)).find(p => p.id === id && p.cat === 'canoe');
        if (!place) return new Response('place not found', {status:404,headers:{'Cache-Control':'no-store'}});
        records = [{name:place.name,kind:'런칭/랜딩',color:'#1976d2',km:0,lines:[[[place.lng,place.lat]]]}];
        version = await combinedPreviewVersion(records);
        if (placeCard) {
          site.searchParams.set('place', place.id);
          site.searchParams.set('placeAt', `${place.lat},${place.lng}`);
          const image = new URL('/place-map/'+encodeURIComponent(place.id)+'.png',url.origin);image.searchParams.set('v', version+'-sat2');
          const html = placeShareHtml({place,shareUrl:url.href,targetUrl:site.href,imageUrl:image.href});
          return new Response(req.method==='HEAD'?null:html,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'public, max-age=60'}});
        }
      } else {
        const id = normalizeCourseShareId(courseImage[1]);
        const result = await combinedPreviewRecords(env, ['course:'+id]);
        records = result.records;
        if (!records.length) return new Response('course not found',{status:404,headers:{'Cache-Control':'no-store'}});
        version = await combinedPreviewVersion(records);
      }
      const headers = {'Content-Type':'image/png','Cache-Control':'public, max-age=300','Access-Control-Allow-Origin':'*'};
      if (req.method==='HEAD') return new Response(null,{headers});
      const key = new Request(url.origin+'/share-map-cache/'+(placeImage?'p':'c')+version+'-sat2');
      const cache = typeof caches !== 'undefined' ? caches.default : null;
      const hit = cache ? await cache.match(key) : null;
      if (hit) return hit;
      const image = await renderRoutePreview(records, await combinedPreviewContext(env), {basemap:true,point:!!placeImage});
      const response = new Response(image,{headers});
      if(cache && ctx.waitUntil)ctx.waitUntil(cache.put(key,response.clone()));
      return response;
    }

    // 회차별 고정 주소: 스티커 미리보기와 코스 상세창으로 이동한다.
    const expeditionShareMatch = url.pathname.match(/^\/e\/([1-9][0-9]{0,2})\/?$/);
    if (expeditionShareMatch && req.method === "GET") {
      const round = Number(expeditionShareMatch[1]);
      const course = await _expeditionShareRecord(env, round);
      if (!course) return new Response("expedition not found", { status: 404, headers: { "Cache-Control": "public, max-age=30" } });
      const site = new URL(env.SITE_URL || "https://canoe.crowdbase.kr/");
      site.searchParams.set("course", course.id);
      site.searchParams.set("detail", "1");
      const html = courseShareHtml({ id: course.id, name: course.name, km: course.km,
        shareUrl: url.toString(), targetUrl: site.toString(), ..._expeditionImage(site, round) });
      return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "public, max-age=60" } });
    }

    // 코스 공유 전용 HTML. 크롤러에는 코스별 OG 메타데이터를 주고 실제 방문자는 지도 URL로 즉시 보낸다.
    const courseShareMatch = url.pathname.match(/^\/c\/(k?[0-9]+)\/?$/);
    if (courseShareMatch && ["GET", "HEAD"].includes(req.method)) {
      const id = normalizeCourseShareId(courseShareMatch[1]);
      const course = await _courseShareRecord(env, id);
      if (!course) return new Response("course not found", { status: 404, headers: { "Cache-Control": "public, max-age=30" } });
      const preview = await _coursePreviewRecord(env.PLACES, id, course.name);
      const site = new URL(env.SITE_URL || "https://canoe.crowdbase.kr/");
      site.searchParams.set("course", id);
      site.searchParams.set("detail", "1");
      const sticker = isSoyangTraverseCourse(course)
        ? { imageUrl: new URL("assets/expedition/soyang_lake_traverse_2026.png", site).toString(), imageType: "image/png", imageWidth: 1234, imageHeight: 1275 }
        : null;
      const { records } = await combinedPreviewRecords(env, ['course:'+id]);
      const mapVersion = records.length ? await combinedPreviewVersion(records) : '';
      const imageUrl = sticker ? sticker.imageUrl : records.length
        ? url.origin+'/course-map/'+encodeURIComponent(id)+'.png?v='+mapVersion+'-sat2'
        : preview ? url.origin+'/course-preview/'+encodeURIComponent(id)+'.jpg?v='+encodeURIComponent(preview.v)
        : BUNDLED_COURSE_PREVIEW_IDS.has(id) ? _bundledCoursePreviewUrl(site,id) : new URL('og.png',site).href;
      const html = courseShareHtml({ id, name: course.name, km: course.km, shareUrl: url.toString(), targetUrl: site.toString(), imageUrl,
        ...(records.length && !sticker ? {imageType:'image/png'} : {}), ...(sticker || {}) });
      return new Response(req.method === "HEAD" ? null : html, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "public, max-age=60" } });
    }

    // 코스 지도 미리보기 JPEG 공개 조회. 버전 쿼리가 바뀌므로 장기 캐시해도 수정본과 충돌하지 않는다.
    const coursePreviewMatch = url.pathname.match(/^\/course-preview\/(k?[0-9]+)\.jpg$/);
    if (coursePreviewMatch && req.method === "GET") {
      const id = normalizeCourseShareId(coursePreviewMatch[1]);
      const course = await _courseShareRecord(env, id);   // 삭제·숨김 코스는 식별자가 남아도 현재 코스로 보지 않는다.
      if (!course) return new Response("not found", { status: 404, headers: { "Cache-Control": "public, max-age=30" } });
      const preview = await _coursePreviewRecord(env.PLACES, id, course.name);
      if (!preview) return Response.redirect(BUNDLED_COURSE_PREVIEW_IDS.has(id)
        ? _bundledCoursePreviewUrl(env.SITE_URL || "https://canoe.crowdbase.kr/", id)
        : new URL("og.png", env.SITE_URL || "https://canoe.crowdbase.kr/").toString(), 302);
      const bytes = Uint8Array.from(atob(preview.b64), (c) => c.charCodeAt(0));
      return new Response(bytes, { headers: {
        "Content-Type": "image/jpeg",
        "Content-Length": String(bytes.byteLength),
        "Cache-Control": url.searchParams.get("v") === preview.v ? "public, max-age=31536000, immutable" : "public, max-age=300",
        "Access-Control-Allow-Origin": "*",
      } });
    }

    // 코스 소유자/관리자가 브라우저에서 렌더한 1200×630 JPEG를 저장한다.
    if (url.pathname === "/course-preview") {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      const J = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return J({ ok: false, error: "method" }, 405);
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "course_preview", ip, 12)) return J({ ok: false, error: "rate-limit" }, 429);
      let body = {}; try { body = await req.json(); } catch (e) {}
      const id = normalizeCourseShareId(body.id);
      const course = await _courseShareRecord(env, id);
      if (!course) return J({ ok: false, error: "not-found" }, 404);
      const uid = String(body.uid || "").slice(0, 40);
      const adminOk = !!env.ADMIN_KEY && _safeEqual(String(body.adminKey || ""), String(env.ADMIN_KEY));
      const ownerOk = !course.static && uid && course.owner === uid && await _memberOk(env, uid, body.tok);
      if (!adminOk && !ownerOk) return J({ ok: false, error: "forbidden" }, 403);
      const match = String(body.img || "").match(/^data:image\/jpeg;base64,([A-Za-z0-9+/=]+)$/);
      if (!match || match[1].length < 100 || match[1].length > 950000 || !match[1].startsWith("/9j/")) return J({ ok: false, error: "bad-image" }, 400);
      const version = Date.now().toString(36);
      await env.PLACES.put(coursePreviewKey(id), JSON.stringify({ v: version, b64: match[1], name: course.name }));
      return J({ ok: true, v: version });
    }

    // 0) 비로그인 방문 로그 — 원본 IP는 저장하지 않고 날짜별 익명 식별자로만 전달
    if (url.pathname.endsWith("/anon-log")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
      };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method === "POST" && env.LOG_WEBHOOK) {
        let b = {};
        try { b = await req.json(); } catch (e) {}
        const ip = req.headers.get("CF-Connecting-IP") || "0";
        const ua = (req.headers.get("User-Agent") || "").slice(0, 300);
        const day = new Date(Date.now() + 9 * 60 * 60 * 1000).toISOString().slice(0, 10);
        const anonId = "anon_" + (await _hmacHex("pv|" + day + "|" + ip + "|" + ua, env.ADMIN_KEY || "paddling")).slice(0, 16);
        const countryRaw = (req.headers.get("CF-IPCountry") || "").toUpperCase();
        const country = /^[A-Z]{2}$/.test(countryRaw) ? countryRaw : "미상";
        const dev = b.dev === "모바일" ? "모바일" : "PC";
        ctx.waitUntil(fetch(env.LOG_WEBHOOK, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: anonId, nick: "비로그인", type: "paddling_anon_visit", dev: dev + " · " + country }),
        }).catch(() => {}));
      }
      return new Response("ok", { headers: cors });
    }

    // 0-1) 로그인 활동 로그(자동로그인 재접속 등) → 브라우저가 호출, Worker가 Sheet 로 전달
    if (url.pathname.endsWith("/log")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
      };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method === "POST") {
        let b = {};
        try { b = await req.json(); } catch (e) {}
        // A: 진짜 카카오 id + 만료 전 서명토큰 + 현재 active 회원만 집계한다.
        const idOk = /^[0-9]+$/.test(String(b.id || ""));
        const uid = String(b.id || "");
        if (idOk && (await _tokOk(env, uid, b.tok)) && _allowedOrigin(req, env)) {
          const member = await _memberGet(env, uid);
          if (memberRecordIsActive(member)) ctx.waitUntil(_recordMemberAccess(env, uid, b.type === "paddling_visit" ? "paddling_visit" : "visit", b.dev, member));
          else if (b.type === "paddling_visit" && env.LOG_WEBHOOK) {
            const pseudonym = await _memberId(env, uid);
            ctx.waitUntil(fetch(env.LOG_WEBHOOK, {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ id: pseudonym, nick: String(b.nick || "").slice(0, 20), type: "paddling_visit", dev: b.dev === "모바일" ? "모바일" : "PC" }),
            }).catch(() => {}));
          }
        }
      }
      return new Response("ok", { headers: cors });   // 항상 ok(공격자에게 정보 비노출)
    }

    // 0-1b) 관리자 키 검증(백도어). 키는 Cloudflare Secret(env.ADMIN_KEY)에만 존재
    if (url.pathname.endsWith("/admincheck")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      // C: 무차별 대입 방어 — IP당 분 10회 제한 + 실패 지연
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "adm", ip, 10)) return new Response(JSON.stringify({ ok: false, rl: true }), { status: 429, headers: { ...cors, "Content-Type": "application/json" } });
      let b = {}; try { b = await req.json(); } catch (e) {}
      const ok = !!env.ADMIN_KEY && String(b.key) === String(env.ADMIN_KEY);
      if (!ok) await new Promise((r) => setTimeout(r, 600));   // 타이밍/속도 둔화
      return new Response(JSON.stringify({ ok: ok }), { headers: { ...cors, "Content-Type": "application/json" } });
    }

    // 0-1c) 관리자 전용 운영 스프레드시트 링크 — URL은 Cloudflare Secret에만 보관
    if (url.pathname.endsWith("/admin-sheet-link")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!env.ADMIN_KEY || String(b.key || "") !== String(env.ADMIN_KEY)) return new Response(JSON.stringify({ ok: false }), { status: 403, headers: { ...cors, "Content-Type": "application/json" } });
      return new Response(JSON.stringify({ ok: true, url: env.SHEET_URL || "" }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
    }

    // 0-1c-2) 관리자 회원 현황. 원본 카카오 ID는 응답하지 않는다.
    if (url.pathname.endsWith("/admin-members")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      const J = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return J({ ok: false }, 405);
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "admin_members", ip, 20)) return J({ ok: false, error: "rate-limit" }, 429);
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!env.ADMIN_KEY || !_safeEqual(String(b.key || ""), String(env.ADMIN_KEY))) return J({ ok: false }, 403);
      const KV = env.PLACES; if (!KV) return J({ ok: false, error: "no-store" }, 500);
      const members = []; let cursor;
      do {
        const page = await KV.list({ prefix: "member:", cursor });
        for (const item of page.keys) {
          try { const member = JSON.parse((await KV.get(item.name)) || "null"); if (member) members.push(publicMemberSummary(member)); } catch (e) {}
        }
        cursor = page.list_complete ? null : page.cursor;
      } while (cursor && members.length < 5000);
      members.sort((a, b2) => b2.lastAt - a.lastAt);
      return J({ ok: true, active: members.filter((m) => m.status === "active"), withdrawnCount: members.filter((m) => m.status !== "active").length });
    }

    // 날짜별 접속 사건. 기존 회원 레코드에 최근 이력만 함께 저장하므로 추가 KV 쓰기는 없다.
    if (url.pathname.endsWith("/admin-access")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      const J = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
      if (!_allowedOrigin(req, env)) return J({ ok: false }, 403);
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return J({ ok: false }, 405);
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "admin_access", ip, 60)) return J({ ok: false, error: "rate-limit" }, 429);
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!env.ADMIN_KEY || !_safeEqual(String(b.key || ""), String(env.ADMIN_KEY))) return J({ ok: false }, 403);
      const window = accessDayWindow(b.day);
      if (!window) return J({ ok: false, error: "invalid-day" }, 400);
      const KV = env.PLACES; if (!KV) return J({ ok: false, error: "no-store" }, 500);
      const members = []; let cursor;
      do {
        const page = await KV.list({ prefix: "member:", cursor });
        // Cloudflare의 동시 연결 상한에 맞춰 소규모 병렬 조회한다.
        for (let i = 0; i < page.keys.length && members.length < 5000; i += 6) {
          const batch = page.keys.slice(i, i + Math.min(6, 5000 - members.length));
          const found = await Promise.allSettled(batch.map((item) => KV.get(item.name)));
          if (found.some((result) => result.status === "rejected")) return J({ ok: false, error: "member-read-failed" }, 503);
          for (const result of found) {
            try { const member = JSON.parse(result.value || "null"); if (member) members.push(member); } catch (e) {}
          }
        }
        cursor = page.list_complete ? null : page.cursor;
      } while (cursor && members.length < 5000);
      const events = dailyMemberAccess(members, window);
      const grouped = b.groupBy === "member";
      const rows = grouped ? groupMemberAccess(events) : events;
      const offset = Math.min(100000, Math.max(0, Math.floor(Number(b.offset) || 0)));
      const limit = Math.min(200, Math.max(1, Math.floor(Number(b.limit) || 100)));
      return J({ ok: true, day: b.day, today: window.today, oldest: window.oldest,
        ...(grouped ? { groupBy: "member", totalEvents: events.length } : {}),
        total: rows.length, items: rows.slice(offset, offset + limit), nextOffset: offset + limit < rows.length ? offset + limit : null });
    }

    // Account-wide, one-time invitation. The DO serializes claims across devices/regions.
    if (url.pathname.endsWith("/channel-welcome")) {
      const origin = req.headers.get("Origin") || "";
      const headers = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type", "Content-Type": "application/json", "Cache-Control": "no-store" };
      const J = (data, status = 200) => new Response(JSON.stringify(data), {status, headers});
      if (!origin || !_allowedOrigin(req, env)) return J({ok: false, error: "forbidden-origin"}, 403);
      if (req.method === "OPTIONS") return new Response(null, {headers});
      if (req.method !== "POST") return J({ok: false, error: "method"}, 405);
      let b; try { b = await req.json(); } catch (_) { return J({ok: false, error: "bad-json"}, 400); }
      const uid = String(b && b.id || "").slice(0, 40);
      if (!uid || !(await _tokOk(env, uid, b && b.tok))) return J({ok: false, error: "relogin"}, 401);
      const member = await _memberGet(env, uid);
      if (!memberRecordIsActive(member)) return J({ok: false, error: "inactive-member"}, 403);
      // New registrations after launch already have an onboarding flow; this campaign is for existing members.
      if (Number(member.channelWelcomeVersion) >= CHANNEL_WELCOME_VERSION) return J({ok: true, show: false});
      if (!env.CHANNEL_WELCOME) return J({ok: false, error: "welcome-store-unavailable"}, 503);
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "channel_welcome_" + await _uidHash(env, uid), ip, 10)) return J({ok: false, error: "rate-limit"}, 429);
      try {
        const account = await _memberId(env, uid);
        const object = env.CHANNEL_WELCOME.get(env.CHANNEL_WELCOME.idFromName("channel-welcome|" + account));
        const response = await object.fetch(new Request("https://welcome.internal/claim", {method: "POST"}));
        if (!response.ok) return J({ok: false, error: "welcome-store-unavailable"}, 503);
        const result = await response.json();
        return J({ok: true, show: result.show === true, version: CHANNEL_WELCOME_VERSION});
      } catch (_) { return J({ok: false, error: "welcome-store-unavailable"}, 503); }
    }

    // 0-1d) 명시적 회원가입/회원상태. 원본 카카오 ID는 KV 키·회원 레코드에 저장하지 않는다.
    if (url.pathname.endsWith("/profile")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type, X-Admin-Key" };
      const J = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES; if (!KV) return J({ ok: false, error: "no-store" }, 500);
      if (req.method === "GET") {
        const uid = String(url.searchParams.get("uid") || "").slice(0, 40);
        if (!uid || !(await _tokOk(env, uid, url.searchParams.get("tok")))) return J({ ok: false, error: "relogin" }, 401);
        const member = await _memberGet(env, uid);
        if (memberRecordIsActive(member)) return J({ ok: true, profile: memberProfile(member), registrationRequired: false });
        if (member && member.status === "withdrawn") return J({ ok: false, error: "withdrawn-member" }, 403);
        let legacy = null; try { legacy = JSON.parse((await KV.get("profile:" + uid)) || "null"); } catch (e) {}
        return J({ ok: true, profile: null, registrationRequired: true, suggestedNick: String((legacy && legacy.nick) || "").slice(0, 20) });
      }
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        const uid = String(b.id || "").slice(0, 40);
        if (!uid || !(await _tokOk(env, uid, b.tok))) return J({ ok: false, error: "relogin" }, 401);
        let current = await _memberGet(env, uid);
        if (b.action === "onboarding-dismiss") {
          if (!memberRecordIsActive(current)) return J({ ok: false, error: "inactive-member" }, 403);
          current.onboardingVersion = ONBOARDING_VERSION;
          current.onboardingStatus = b.outcome === "completed" ? "completed" : "skipped";
          current.onboardingAt = Date.now();
          current.updatedAt = current.onboardingAt;
          await _memberPut(env, uid, current);
          return J({ ok: true, profile: memberProfile(current) });
        }
        if (b.action === "mypage-tour-seen") {
          if (!memberRecordIsActive(current)) return J({ ok: false, error: "inactive-member" }, 403);
          current.mypageTourSeen = Date.now();
          current.updatedAt = Date.now();
          await _memberPut(env, uid, current);
          return J({ ok: true, profile: memberProfile(current) });
        }
        if (b.action === "legend-prefs") {
          if (!_allowedOrigin(req, env)) return J({ ok: false, error: "forbidden-origin" }, 403);
          if (!memberRecordIsActive(current)) return J({ ok: false, error: "inactive-member" }, 403);
          const ip = req.headers.get("CF-Connecting-IP") || "0";
          if (await _rateLimited(env, "legend_" + (await _uidHash(env, uid)), ip, 30)) return J({ ok: false, error: "rate-limit" }, 429);
          current.legendPrefs = normalizeLegendPrefs(b.legendPrefs);
          current.updatedAt = Date.now();
          await _memberPut(env, uid, current);
          return J({ ok: true, profile: memberProfile(current) });
        }
        if (b.action === "course-visibility") {
          if (!_allowedOrigin(req, env)) return J({ ok: false, error: "forbidden-origin" }, 403);
          if (!memberRecordIsActive(current)) return J({ ok: false, error: "inactive-member" }, 403);
          const ip = req.headers.get("CF-Connecting-IP") || "0";
          if (await _rateLimited(env, "course_visibility_" + (await _uidHash(env, uid)), ip, 30)) return J({ ok: false, error: "rate-limit" }, 429);
          current.courseHiddenIds = normalizeCourseHiddenIds(b.courseHiddenIds);
          current.updatedAt = Date.now();
          await _memberPut(env, uid, current);
          return J({ ok: true, profile: memberProfile(current) });
        }
        if (b.action === "weekend-profile") {
          if (!_allowedOrigin(req, env)) return J({ ok: false, error: "forbidden-origin" }, 403);
          if (!memberRecordIsActive(current)) return J({ ok: false, error: "inactive-member" }, 403);
          if (b.weekendPrivacyAgreed !== true) return J({ ok: false, error: "weekend-consent-required", message: "맞춤 추천 정보 수집·이용에 동의해 주세요." }, 400);
          const ip = req.headers.get("CF-Connecting-IP") || "0";
          if (await _rateLimited(env, "weekend_profile_" + current.memberId, ip, 20)) return J({ ok: false, error: "rate-limit" }, 429);
          let weekendProfile;
          try { weekendProfile = normalizeWeekendProfile(b.weekendProfile); }
          catch (e) { return J({ ok: false, error: "weekend-profile-required", field: e.field, message: e.message }, 400); }
          const wasComplete = weekendProfileIsComplete(current.weekendProfile);
          const changed = !wasComplete || JSON.stringify(current.weekendProfile) !== JSON.stringify(weekendProfile);
          if (!changed) return J({ ok: true, profile: memberProfile(current), unchanged: true });
          current.weekendProfile = weekendProfile;
          current.weekendRevision = (Number(current.weekendRevision) || 0) + 1;
          current.weekendUpdatedAt = Date.now();
          current.weekendConsentAt = Date.now();
          current.weekendPrivacyVersion = "2026-12-24-v2";
          current.updatedAt = Date.now();
          await _memberPut(env, uid, current);
          if (env.LOG_WEBHOOK) ctx.waitUntil(notifyWeekendProfile(env, { ...current }, wasComplete ? "update" : "completion"));
          return J({ ok: true, profile: memberProfile(current) });
        }
        if (b.action === "change-nick") {
          if (!_allowedOrigin(req, env)) return J({ ok: false, error: "forbidden-origin" }, 403);
          if (!memberRecordIsActive(current)) return J({ ok: false, error: "inactive-member" }, 403);
          const ip = req.headers.get("CF-Connecting-IP") || "0";
          if (await _rateLimited(env, "nick_" + current.memberId, ip, 10)) return J({ ok: false, error: "rate-limit" }, 429);
          const nick = String(b.nick || "").trim().replace(/\s+/g, " ");
          if (nick.length < 2 || nick.length > 20 || !/^[\p{L}\p{N}._ -]+$/u.test(nick) || /^(관리자|admin|마이카누|카누맵)$/i.test(nick)) return J({ ok: false, error: "invalid" }, 400);
          if (nick === current.nick) return J({ ok: false, error: "unchanged" }, 400);
          const now = Date.now(), availableAt = Number(current.nickChangedAt) + NICK_CHANGE_INTERVAL_MS;
          if (current.nickChangedAt && now < availableAt) return J({ ok: false, error: "cooldown", availableAt }, 429);
          const oldKey = "member_nick:" + String(current.nick || "").toLocaleLowerCase("ko-KR");
          const newKey = "member_nick:" + nick.toLocaleLowerCase("ko-KR");
          const owner = await KV.get(newKey);
          if (owner && String(owner) !== current.memberId) return J({ ok: false, error: "duplicate" }, 409);
          // 같은 정규화 닉네임은 인덱스 이동이 필요 없다.
          if (newKey !== oldKey) await KV.put(newKey, current.memberId);
          try { await _memberPut(env, uid, { ...current, nick, nickChangedAt: now, updatedAt: now }); }
          catch (e) { if (newKey !== oldKey && !owner) await KV.delete(newKey); throw e; }
          if (newKey !== oldKey && (await KV.get(oldKey)) === current.memberId) await KV.delete(oldKey);
          return J({ ok: true, profile: memberProfile({ ...current, nick, nickChangedAt: now, updatedAt: now }) });
        }
        if (b.action === "withdraw") {
          if (!memberRecordIsActive(current)) return J({ ok: false, error: "inactive-member" }, 403);
          const oldNick = String(current.nick || ""), norm = oldNick.toLocaleLowerCase("ko-KR");
          const nk = "member_nick:" + norm;
          if ((await KV.get(nk)) === current.memberId) await KV.delete(nk);
          current.status = "withdrawn";
          current.withdrawnAt = Date.now();
          current.updatedAt = current.withdrawnAt;
          current.nick = "탈퇴회원";
          delete current.lastDevice;
          delete current.weekendProfile;
          delete current.weekendConsentAt;
          delete current.weekendPrivacyVersion;
          delete current.weekendRevision;
          delete current.weekendUpdatedAt;
          await _memberPut(env, uid, current);
          return J({ ok: true, status: "withdrawn" });
        }
        if (current && current.status === "withdrawn") return J({ ok: false, error: "withdrawn-member" }, 403);
        if (memberRecordIsActive(current)) return J({ ok: true, profile: memberProfile(current) });
        if (b.termsAgreed !== true || b.privacyAgreed !== true) return J({ ok: false, error: "consent-required" }, 400);
        if (!_allowedOrigin(req, env)) return J({ ok: false, error: "forbidden-origin" }, 403);
        let weekendProfile;
        try { weekendProfile = normalizeWeekendProfile(b.weekendProfile); }
        catch (e) { return J({ ok: false, error: "weekend-profile-required", field: e.field, message: e.message }, 400); }
        const nick = String(b.nick || "").trim().replace(/\s+/g, " ").slice(0, 20);
        const norm = nick.toLocaleLowerCase("ko-KR");
        if (nick.length < 2 || !/^[\p{L}\p{N}._ -]+$/u.test(nick) || /^(관리자|admin|마이카누|카누맵)$/i.test(nick)) return J({ ok: false, error: "invalid" }, 400);
        const memberId = await _memberId(env, uid), nk = "member_nick:" + norm;
        const owner = await KV.get(nk);
        if (owner && String(owner) !== memberId) return J({ ok: false, error: "duplicate" }, 409);
        const now = Date.now();
        current = {
          v: 1, memberId, status: "active", nick,
          weekendProfile, weekendConsentAt: now, weekendPrivacyVersion: "2026-12-24-v2", weekendRevision: 1, weekendUpdatedAt: now,
          joinedAt: (current && Number(current.joinedAt)) || now,
          consentAt: now, termsVersion: TERMS_VERSION, privacyVersion: PRIVACY_VERSION,
          channelWelcomeVersion: CHANNEL_WELCOME_VERSION,
          mypageTourSeen: 0, onboardingVersion: 0, onboardingStatus: "pending",
          loginCount: Math.max(0, Number(current && current.loginCount) || 0),
          visitCount: Math.max(0, Number(current && current.visitCount) || 0), updatedAt: now,
        };
        await KV.put(nk, memberId); await _memberPut(env, uid, current);
        if (env.LOG_WEBHOOK) ctx.waitUntil(notifyNewMember(env, { ...current }));
        await _recordMemberAccess(env, uid, "login", b.dev, current);
        return J({ ok: true, profile: memberProfile(current) });
      }
      return J({ ok: false, error: "method" }, 405);
    }

    // 최근 추가된 공개 운영 코스와 런칭·랜딩지 — 회원별 1회 안내
    if (url.pathname.endsWith("/recent-additions")) {
      const origin = req.headers.get("Origin") || "";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type, X-User-Id, X-Auth-Token" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "GET" && req.method !== "POST") return new Response("method", { status: 405, headers: cors });
      if (!origin || !_allowedOrigin(req, env)) return new Response("forbidden-origin", { status: 403, headers: cors });
      const uid = String(req.headers.get("X-User-Id") || "").slice(0, 40);
      if (!uid || !(await _memberOk(env, uid, req.headers.get("X-Auth-Token")))) return new Response("unauthorized", { status: 401, headers: cors });
      const KV = env.PLACES;
      if (!KV) return new Response("no-store", { status: 500, headers: cors });
      const key = "recent_seen:" + (await _memberId(env, uid));
      let saved = []; try { saved = JSON.parse((await KV.get(key)) || "[]"); } catch (e) {}
      const seen = new Set((Array.isArray(saved) ? saved : []).filter((id) => typeof id === "string"));
      if (req.method === "POST") {
        const ip = req.headers.get("CF-Connecting-IP") || "0";
        if (await _rateLimited(env, "recent_" + (await _uidHash(env, uid)), ip, 30)) return new Response("rate-limit", { status: 429, headers: cors });
        let body = {}; try { body = await req.json(); } catch (e) {}
        const ids = Array.isArray(body.ids) ? body.ids.slice(0, 8) : [];
        const available = await _recentAdditions(KV, seen, Infinity);
        const allowed = new Set([...seen, ...available.courses.map((item) => "course:" + item.id), ...available.places.map((item) => "place:" + item.id)]);
        const valid = ids.filter((id) => typeof id === "string" && /^(?:course:k\d{13}|place:[A-Za-z0-9_-]{1,30})$/.test(id) && allowed.has(id));
        if (!valid.length) return new Response("bad", { status: 400, headers: cors });
        for (const id of valid) seen.add(id);
        await KV.put(key, JSON.stringify([...seen]));
        return new Response(JSON.stringify({ ok: true }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
      }
      const history = url.searchParams.get("history") === "1";
      const result = await _recentAdditions(KV, history ? new Set() : seen, history ? 20 : 4);
      return new Response(JSON.stringify(result), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
    }

    // 0-1e) 런칭·랜딩 보호 API — 로그인 + bbox/검색 제한 + no-store
    if (url.pathname.endsWith("/launch-sites")) {
      const origin = req.headers.get("Origin") || "";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, OPTIONS", "Access-Control-Allow-Headers": "Content-Type, X-User-Id, X-Auth-Token, X-Admin-Key" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "GET") return new Response("method", { status: 405, headers: cors });
      if (!origin || !_allowedOrigin(req, env)) return new Response("forbidden-origin", { status: 403, headers: cors });
      const uid = String(req.headers.get("X-User-Id") || "").slice(0, 40), tok = req.headers.get("X-Auth-Token") || "";
      if (!uid || !(await _memberOk(env, uid, tok))) return new Response(JSON.stringify({ error: "inactive-member" }), { status: 401, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "launch_" + (await _uidHash(env, uid)), ip, 30))
        return new Response(JSON.stringify({ error: "rate-limit" }), { status: 429, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store", "Retry-After": "60" } });
      const KV = env.PLACES; if (!KV) return new Response("no-store", { status: 500, headers: cors });
      const includeCandidates = !!env.ADMIN_KEY && String(req.headers.get("X-Admin-Key") || "") === String(env.ADMIN_KEY);
      let list = await _launchAll(KV, includeCandidates);
      const wantedId = String(url.searchParams.get("id") || "").slice(0, 30);
      if (wantedId) {
        list = list.filter((x) => x.id === wantedId).slice(0, 1);
        return new Response(JSON.stringify({ items: await appendVerifiedLaunchFacilities(KV, list), truncated: false }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
      }
      const q = String(url.searchParams.get("q") || "").trim().toLocaleLowerCase("ko-KR").replace(/\s+/g, "").slice(0, 40);
      if (q) {
        if (q.length < 2) list = [];
        else list = list.filter((x) => x.name.toLocaleLowerCase("ko-KR").replace(/\s+/g, "").includes(q)).slice(0, 10);
        return new Response(JSON.stringify({ items: await appendVerifiedLaunchFacilities(KV, list), truncated: false }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
      }
      const vals = String(url.searchParams.get("bbox") || "").split(",").map(Number);
      if (vals.length !== 4 || vals.some((x) => !isFinite(x))) return new Response(JSON.stringify({ error: "bbox" }), { status: 400, headers: { ...cors, "Content-Type": "application/json" } });
      let [w, s, e, n] = vals; if (w > e) [w, e] = [e, w]; if (s > n) [s, n] = [n, s];
      if (e - w > 9 || n - s > 8 || w < 123 || e > 132 || s < 32 || n > 40) return new Response(JSON.stringify({ error: "bbox-range" }), { status: 400, headers: { ...cors, "Content-Type": "application/json" } });
      const cy = (s + n) / 2, cx = (w + e) / 2;
      list = list.filter((x) => x.lng >= w && x.lng <= e && x.lat >= s && x.lat <= n)
        .sort((a, b) => ((a.lat - cy) ** 2 + (a.lng - cx) ** 2) - ((b.lat - cy) ** 2 + (b.lng - cx) ** 2));
      const truncated = list.length > 80; list = list.slice(0, 80);
      return new Response(JSON.stringify({ items: await appendVerifiedLaunchFacilities(KV, list), truncated }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
    }

    // 0-1f) 런칭 원본 동기화/복원 — 일일 수집·관리자 전용
    if (url.pathname.endsWith("/launch-sites-admin")) {
      const origin = req.headers.get("Origin") || "*", cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return new Response("method", { status: 405, headers: cors });
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!env.ADMIN_KEY || String(b.adminKey || "") !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
      const KV = env.PLACES; if (!KV) return new Response("no-store", { status: 500, headers: cors });
      if (b.action === "get") {
        const source = await KV.get("launch_source_v1");
        return new Response(source || '{"version":2,"items":{}}', { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      }
      if (b.action === "sync") {
        const records = Array.isArray(b.records) ? b.records.slice(0, 1000) : null;
        const source = b.source && typeof b.source === "object" ? b.source : null;
        if (!records || !source || records.some((x) => !x || !x.id || !isFinite(Number(x.lat)) || !isFinite(Number(x.lng)))) return new Response("bad", { status: 400, headers: cors });
        let previous = [], recent = {};
        try { previous = JSON.parse((await KV.get("launch_sites_v1")) || "[]"); } catch (e) {}
        try { recent = JSON.parse((await KV.get("launch_recent_v1")) || "{}"); } catch (e) {}
        if (Array.isArray(previous) && previous.length) {
          const oldIds = new Set(previous.map((item) => String(item && item.id || "")));
          const addedAt = Date.now();
          for (const item of records) if (!oldIds.has(String(item.id))) recent[String(item.id)] = addedAt;
          recent = Object.fromEntries(Object.entries(recent).sort((a, b) => Number(b[1]) - Number(a[1])).slice(0, 200));
          await KV.put("launch_recent_v1", JSON.stringify(recent));
        }
        await KV.put("launch_sites_v1", JSON.stringify(records)); await KV.put("launch_source_v1", JSON.stringify(source));
        return new Response(JSON.stringify({ ok: true, count: records.length }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      }
      return new Response("bad-action", { status: 400, headers: cors });
    }

    // 0-2) 등록 장소 저장/조회 (Cloudflare KV: env.PLACES, 어드민: env.ADMIN_KEY)
    if (url.pathname.endsWith("/places")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
      };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      if (req.method === "GET") return new Response("use-launch-sites", { status: 410, headers: { ...cors, "Cache-Control": "no-store" } });
      if (req.method === "POST") {
        let b = {};
        try { b = await req.json(); } catch (e) {}
        if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY))
          return new Response("forbidden", { status: 403, headers: cors });
        if (!KV) return new Response("no-store", { status: 500, headers: cors });
        const lat = Number(b.lat), lng = Number(b.lng);
        const name = String(b.name || "").slice(0, 60);
        const cat = (b.cat === "명소" || b.cat === "spot") ? "명소" : (b.cat === "candidate" ? "candidate" : "런칭랜딩");
        if (!name || !isFinite(lat) || !isFinite(lng))
          return new Response("bad", { status: 400, headers: cors });
        let arr = [];
        try { arr = JSON.parse((await KV.get("places")) || "[]"); } catch (e) {}
        arr.push({ name, cat, lat, lng, by: String(b.nick || ""), t: Date.now() });
        await KV.put("places", JSON.stringify(arr));
        return new Response("ok", { headers: cors });
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-3) 장소별 코멘트 (관리자 코멘트 + 사용자 코멘트). KV key = "cmt:<slug>"
    if (url.pathname.endsWith("/comments")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, X-User-Id, X-Auth-Token",
      };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const EMPTY = '{"admin":"","list":[]}';
      if (req.method === "GET") {
        const slug = (url.searchParams.get("place") || "").slice(0, 40);
        const uid = String(req.headers.get("X-User-Id") || "").slice(0, 40);
        const viewerId = uid && await _memberOk(env, uid, req.headers.get("X-Auth-Token")) ? await _memberId(env, uid) : "";
        if (viewerId) {
          let obj = {}; try { obj = JSON.parse((KV && slug && await KV.get("cmt:" + slug)) || EMPTY); } catch (e) {}
          return new Response(JSON.stringify(_publicComments(obj, viewerId)), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
        }
        return _cacheJson(ctx, url.toString(), async () => {
          const data = KV && slug ? await KV.get("cmt:" + slug) : null;
          let obj = {}; try { obj = JSON.parse(data || EMPTY); } catch (e) {}
          return new Response(JSON.stringify(_publicComments(obj)), { headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=60" } });
        }, 60);
      }
      if (req.method === "POST") {
        let b = {};
        try { b = await req.json(); } catch (e) {}
        if (b.action === "export") {   // 어드민: 기존 KV 코멘트 전체를 시트로 백필
          if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
          if (!KV || !env.LOG_WEBHOOK) return new Response("no-store", { status: 500, headers: cors });
          let cursor, n = 0;
          let sent = {}; try { sent = JSON.parse((await KV.get("cmt_exported")) || "{}"); } catch (e) {}   // 이미 보낸 것
          do {
            const lst = await KV.list({ prefix: "cmt:", cursor });
            for (const k of lst.keys) {
              let o = {}; try { o = JSON.parse((await KV.get(k.name)) || "{}"); } catch (e) {}
              const place = o.name || k.name.slice(4);
              if (o.admin) {   // 관리자 코멘트
                const sig = k.name + "#admin#" + o.admin;
                if (!sent[sig]) {
                  await fetch(env.LOG_WEBHOOK, { method: "POST", headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ type: "comment", place: String(place).slice(0, 60), nick: "📌관리자", text: o.admin }) }).catch(function () {});
                  sent[sig] = 1; n++;
                }
              }
              for (const c of (o.list || [])) {
                const sig = k.name + "#" + (c.t || "") + "#" + (c.text || "");
                if (!sent[sig]) {
                  const imgU = c.img ? (url.origin + "/img?k=" + c.img) : "";
                  await fetch(env.LOG_WEBHOOK, { method: "POST", headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ type: "comment", cid: c.id || "", place: String(place).slice(0, 60), nick: c.nick || "", text: c.text || "", stars: c.stars || "", img: imgU }) }).catch(function () {});
                  sent[sig] = 1; n++;
                }
              }
            }
            cursor = lst.list_complete ? null : lst.cursor;
          } while (cursor);
          await KV.put("cmt_exported", JSON.stringify(sent));
          return new Response(JSON.stringify({ ok: true, exported: n }), { headers: { ...cors, "Content-Type": "application/json" } });
        }
        const slug = String(b.place || "").slice(0, 40);
        if (!slug) return new Response("bad", { status: 400, headers: cors });
        const commentLimit = slug.startsWith("course_") ? 500 : 100;
        if (!KV) return new Response("no-store", { status: 500, headers: cors });
        const clearCommentCache = () => caches.default.delete(new Request(url.origin + url.pathname + "?place=" + encodeURIComponent(slug), { method: "GET" }));
        let obj = { admin: "", list: [] };
        try { obj = JSON.parse((await KV.get("cmt:" + slug)) || EMPTY); } catch (e) {}
        if (!Array.isArray(obj.list)) obj.list = [];
        const saveWithAudit = async (action, cid, actor, before, after) => {
          const at = Date.now(), auditKey = "cmt_audit:" + at + ":" + crypto.randomUUID();
          const event = { action, place: slug, cid, actor, at, before, after, status: "attempted" };
          await KV.put(auditKey, JSON.stringify(event));
          await KV.put("cmt:" + slug, JSON.stringify(obj));
          await KV.put(auditKey, JSON.stringify({ ...event, status: "applied" }));
          ctx.waitUntil(clearCommentCache());
          if (env.LOG_WEBHOOK && (action === "edit" || action === "delete")) {
            const oldText = String((before && before.text) || ""), nextText = String((after && after.text) || "");
            const oldImage = before && before.img ? url.origin + "/img?k=" + before.img : "";
            ctx.waitUntil(fetch(env.LOG_WEBHOOK, { method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ type: "comment", cid, place: String(obj.name || slug).slice(0, 60),
                nick: String((before && before.nick) || ""), text: action === "delete" ? "[삭제] " + oldText : "[수정] " + oldText + " → " + nextText,
                stars: (before && before.stars) || "", img: oldImage }) }).catch(() => {}));
          }
        };
        if (b.action === "cmtdel" || b.action === "cmtedit") {
          const cid = Number(b.cid);
          const victim = obj.list.find((c) => c.id === cid);
          if (!victim) return new Response("not found", { status: 404, headers: cors });
          const adminOk = !!env.ADMIN_KEY && _safeEqual(String(b.adminKey || ""), String(env.ADMIN_KEY));
          const uid = String(b.id || "").slice(0, 40);
          const memberOk = !adminOk && uid && await _memberOk(env, uid, b.tok);
          if (!adminOk && !memberOk) return new Response("relogin", { status: 401, headers: cors });
          const actor = adminOk ? "admin" : await _memberId(env, uid);
          if (!adminOk && (!victim.ownerId || !_safeEqual(victim.ownerId, actor))) return new Response("forbidden", { status: 403, headers: cors });
          if (b.rev != null && Number(b.rev) !== (Number(victim.rev) || 1)) return new Response("stale comment", { status: 409, headers: cors });
          const before = { ...victim };
          if (b.action === "cmtdel") {
            obj.list = obj.list.filter((c) => c.id !== cid);
            await saveWithAudit("delete", cid, actor, before, null);
            if (victim.img) ctx.waitUntil(KV.delete("img:" + victim.img));
          } else {
            const text = String(b.text || "").trim();
            if (text.length > commentLimit) return new Response("comment too long", { status: 400, headers: cors });
            if (!text && !victim.img) return new Response("bad", { status: 400, headers: cors });
            victim.text = text;
            victim.editedAt = Date.now();
            victim.rev = (Number(victim.rev) || 1) + 1;
            await saveWithAudit("edit", cid, actor, before, { ...victim });
          }
          return new Response(JSON.stringify({ ok: true, comments: _publicComments(obj, adminOk ? "" : actor) }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
        }
        let audit;
        let viewerId = "";
        if (b.admin) {
          if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
          const previous = String(obj.admin || "");
          obj.admin = String(b.text || "").slice(0, 300);
          audit = { action: "admin_edit", cid: "admin", actor: "admin", before: { text: previous }, after: { text: obj.admin } };
          // 관리자 코멘트도 시트에 기록(중복 방지)
          if (env.LOG_WEBHOOK && obj.admin) {
            const sig = "cmt:" + slug + "#admin#" + obj.admin, pl = String(b.name || slug).slice(0, 60), txt = obj.admin;
            ctx.waitUntil((async () => { try {
              let sent = {}; try { sent = JSON.parse((await KV.get("cmt_exported")) || "{}"); } catch (e) {}
              if (sent[sig]) return;
              await fetch(env.LOG_WEBHOOK, { method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ type: "comment", place: pl, nick: "📌관리자", text: txt }) }).catch(function () {});
              sent[sig] = 1; await KV.put("cmt_exported", JSON.stringify(sent));
            } catch (e) {} })());
          }
        } else {
          if (!b.id) return new Response("forbidden", { status: 403, headers: cors });
          if (!(await _memberOk(env, String(b.id), b.tok))) return new Response("relogin", { status: 401, headers: cors });
          const member = await _memberGet(env, String(b.id));
          viewerId = await _memberId(env, String(b.id));
          const text = String(b.text || "").trim();
          if (text.length > commentLimit) return new Response("comment too long", { status: 400, headers: cors });
          const imgKey = String(b.img || "").replace(/[^a-zA-Z0-9_]/g, "").slice(0, 40);
          if (!text && !imgKey) return new Response("bad", { status: 400, headers: cors });
          const cnick = String((member && member.nick) || "익명").slice(0, 20);
          if (b.name) obj.name = String(b.name).slice(0, 60);   // 장소명 저장(백필/표시용)
          let cseq = 0; try { cseq = parseInt((await KV.get("cmt_seq")) || "0", 10) || 0; } catch (e) {}
          cseq++; await KV.put("cmt_seq", String(cseq));   // 코멘트 전역 ID
          const ct = Date.now();
          const stars = Math.round(Number(b.stars));
          const item = { id: cseq, ownerId: viewerId, nick: cnick, text: text, t: ct, rev: 1 };
          if (stars >= 1 && stars <= 5) item.stars = stars;
          if (imgKey) item.img = imgKey;
          obj.list.push(item);
          if (obj.list.length > 500) obj.list = obj.list.slice(-500);
          audit = { action: "create", cid: cseq, actor: viewerId, before: null, after: { ...item } };
          if (stars >= 1 && stars <= 5) {   // 별점도 함께 반영(평균용 rate_<slug>)
            const rk = "rate_" + slug;
            let rm = {}; try { rm = JSON.parse((await KV.get(rk)) || "{}"); } catch (e) {}
            rm[String(b.id)] = stars; await KV.put(rk, JSON.stringify(rm));
          }
          // 새 코멘트 → 시트(중복 방지)
          if (env.LOG_WEBHOOK) {
            const sig = "cmt:" + slug + "#" + ct + "#" + text, pl = String(b.name || slug).slice(0, 60);
            ctx.waitUntil((async () => { try {
              let sent = {}; try { sent = JSON.parse((await KV.get("cmt_exported")) || "{}"); } catch (e) {}
              if (sent[sig]) return;
              const imgU = imgKey ? (url.origin + "/img?k=" + imgKey) : "";
              await fetch(env.LOG_WEBHOOK, { method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ type: "comment", notify: true, cid: cseq, place: pl, nick: cnick, text: text, stars: (stars >= 1 && stars <= 5) ? stars : "", img: imgU }) }).catch(function () {});
              sent[sig] = 1; await KV.put("cmt_exported", JSON.stringify(sent));
            } catch (e) {} })());
          }
        }
        await saveWithAudit(audit.action, audit.cid, audit.actor, audit.before, audit.after);
        return new Response(JSON.stringify({ ok: true, comments: _publicComments(obj, viewerId) }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-3b) 일반 사용자 장소 제안 → Google Sheet(suggestions 탭)
    // 0-2e) 장소 카테고리 오버라이드(관리자) — KV "placecat" = {placeId: 'spot'|'canoe'|'candidate'}
    if (url.pathname.endsWith("/placecat")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (s) => new Response(s, { headers: { ...cors, "Content-Type": "application/json" } });
      if (req.method === "GET") return new Response("use-launch-sites", { status: 410, headers: { ...cors, "Cache-Control": "no-store" } });
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
        if (!KV) return new Response("no-store", { status: 500, headers: cors });
        let m = {}; try { m = JSON.parse((await KV.get("placecat")) || "{}"); } catch (e) {}
        const id = String(b.id || "").slice(0, 20);
        if (!id) return new Response("bad", { status: 400, headers: cors });
        const cat = (b.cat === "spot" || b.cat === "canoe" || b.cat === "candidate") ? b.cat : null;
        if (cat) m[id] = cat; else delete m[id];   // null = 기본 분류 복원
        await KV.put("placecat", JSON.stringify(m));
        return J(JSON.stringify({ ok: true }));
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-2f) 통합 장소 오버라이드(관리자) — KV "placeover" = {id: {name?,memo?,cat?,del?,new?,lat?,lng?}}
    // 임베드 점 수정/삭제/분류 + 앱 신규 등록을 id 하나로 통합 관리(D1 호환: id=행). 원본 비파괴.
    if (url.pathname.endsWith("/placeover")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (s) => new Response(s, { headers: { ...cors, "Content-Type": "application/json" } });
      if (req.method === "GET") return new Response("use-launch-sites", { status: 410, headers: { ...cors, "Cache-Control": "no-store" } });
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
        if (!KV) return new Response("no-store", { status: 500, headers: cors });
        let m = {}; try { m = JSON.parse((await KV.get("placeover")) || "{}"); } catch (e) {}
        const id = String(b.id || "").slice(0, 40);
        if (!id) return new Response("bad", { status: 400, headers: cors });
        if (b.clear) { delete m[id]; }   // 오버라이드 완전 해제(원복)
        else {
          const cur = m[id] || {};
          if (b.name != null) cur.name = String(b.name).slice(0, 60);
          if (b.memo != null) cur.memo = String(b.memo).slice(0, 500);
          if (b.cat != null) { const c = (b.cat === "spot" || b.cat === "canoe" || b.cat === "candidate") ? b.cat : null; if (c) cur.cat = c; }
          if (b.del != null) cur.del = b.del ? 1 : 0;
          if (b.new) { cur.new = 1; if (!cur.createdAt) cur.createdAt = Date.now(); }
          if (b.lat != null && isFinite(Number(b.lat))) cur.lat = Number(b.lat);
          if (b.lng != null && isFinite(Number(b.lng))) cur.lng = Number(b.lng);
          m[id] = cur;
        }
        await KV.put("placeover", JSON.stringify(m));
        // 위치 이동 시 좌표 slug 기반 데이터 이관: 코멘트·평점·즐겨찾기(전 사용자)
        const mvFrom = String(b.mvFrom || "").slice(0, 40), mvTo = String(b.mvTo || "").slice(0, 40);
        if (mvFrom && mvTo && mvFrom !== mvTo) {
          // 코멘트 cmt:<slug> (대상 있으면 병합)
          const cFrom = await KV.get("cmt:" + mvFrom);
          if (cFrom) {
            const cTo = await KV.get("cmt:" + mvTo);
            if (!cTo) { await KV.put("cmt:" + mvTo, cFrom); }
            else { let a = {}, bb = {}; try { a = JSON.parse(cTo); } catch (e) {} try { bb = JSON.parse(cFrom); } catch (e) {}
              a.list = (a.list || []).concat(bb.list || []); if (!a.admin && bb.admin) a.admin = bb.admin;
              await KV.put("cmt:" + mvTo, JSON.stringify(a)); }
            await KV.delete("cmt:" + mvFrom);
          }
          // 평점 rate_<slug> (uid→stars 병합)
          const rFrom = await KV.get("rate_" + mvFrom);
          if (rFrom) { let rm = {}, rt = {}; try { rm = JSON.parse(rFrom); } catch (e) {}
            const rTo = await KV.get("rate_" + mvTo); try { rt = rTo ? JSON.parse(rTo) : {}; } catch (e) {}
            Object.assign(rt, rm); await KV.put("rate_" + mvTo, JSON.stringify(rt)); await KV.delete("rate_" + mvFrom); }
          // 즐겨찾기 favs_<uid> 전체 스캔 — 항목 t===mvFrom 을 mvTo+새좌표로 갱신
          const nlat = (b.lat != null) ? Number(b.lat) : null, nlng = (b.lng != null) ? Number(b.lng) : null;
          let cursor;
          do {
            const lst = await KV.list({ prefix: "favs_", cursor });
            for (const ky of lst.keys) {
              let arr = []; try { arr = JSON.parse((await KV.get(ky.name)) || "[]"); } catch (e) {}
              let ch = false;
              arr = arr.map((x) => { if (x && x.t === mvFrom) { ch = true; return { ...x, t: mvTo, lat: nlat != null ? nlat : x.lat, lng: nlng != null ? nlng : x.lng }; } return x; });
              if (ch) await KV.put(ky.name, JSON.stringify(arr));
            }
            cursor = lst.list_complete ? null : lst.cursor;
          } while (cursor);
        }
        return J(JSON.stringify({ ok: true }));
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-1d) 수집 결과 보고 → 시트(LOG_WEBHOOK, type:collect). ADMIN_KEY 필수.
    if (url.pathname.endsWith("/report")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
      if (env.LOG_WEBHOOK) ctx.waitUntil(fetch(env.LOG_WEBHOOK, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ type: "collect", status: String(b.status || "").slice(0, 40), added: Number(b.added) || 0, detail: String(b.detail || "").slice(0, 500) }),
      }).catch(() => {}));
      return new Response(JSON.stringify({ ok: true }), { headers: { ...cors, "Content-Type": "application/json" } });
    }

    // 0-1c) 관리자 정리 — 테스트/잔재 데이터 조회·삭제. ADMIN_KEY 필수.
    if (url.pathname.endsWith("/cleanup")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
      const KV = env.PLACES; if (!KV) return new Response("no-store", { status: 500, headers: cors });
      const J = (o) => new Response(JSON.stringify(o), { headers: { ...cors, "Content-Type": "application/json" } });
      const isNumeric = (s) => /^[0-9]+$/.test(String(s));   // 진짜 카카오 id = 숫자
      const report = { board: [], favs: [], rate: [], utrips: [], trips: [] };
      // board: 비숫자 uid 항목
      let bd = {}; try { bd = JSON.parse((await KV.get("board")) || "{}"); } catch (e) {}
      for (const k of Object.keys(bd)) if (!isNumeric(k)) report.board.push(k);
      // favs_/utrips_/trip: 키 스캔
      let cursor;
      do {
        const lst = await KV.list({ cursor });
        for (const it of lst.keys) {
          const n = it.name;
          if (n.startsWith("favs_") && !isNumeric(n.slice(5))) report.favs.push(n);
          else if (n.startsWith("utrips:") && !isNumeric(n.slice(7))) report.utrips.push(n);
          else if (n.startsWith("trip:") && !isNumeric(n.slice(5).split("_")[0])) report.trips.push(n);
          else if (n.startsWith("rate_")) {   // rate: 비숫자 uid 표 제거 또는 빈 표
            try { const rm = JSON.parse((await KV.get(n)) || "{}");
              const bad = Object.keys(rm).filter((u) => !isNumeric(u));
              if (bad.length) report.rate.push({ k: n, bad });
            } catch (e) {}
          }
        }
        cursor = lst.list_complete ? null : lst.cursor;
      } while (cursor);

      if (b.dry) return J({ dry: true, report });   // 미리보기

      // 실제 삭제
      let removed = 0;
      for (const k of report.board) { delete bd[k]; removed++; }
      if (report.board.length) await KV.put("board", JSON.stringify(bd));
      for (const n of report.favs) { await KV.delete(n); removed++; }
      for (const n of report.utrips) { await KV.delete(n); removed++; }
      for (const n of report.trips) { await KV.delete(n); removed++; }
      for (const r of report.rate) {
        try { const rm = JSON.parse((await KV.get(r.k)) || "{}");
          for (const u of r.bad) delete rm[u];
          if (Object.keys(rm).length) await KV.put(r.k, JSON.stringify(rm)); else await KV.delete(r.k);
          removed++;
        } catch (e) {}
      }
      return J({ ok: true, removed, report });
    }

    // 0-2c) 이미지 업로드(로그인 사용자) — KV에 base64 저장(클라가 압축). 추후 R2 이전(8c).
    if (url.pathname.endsWith("/upload")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return new Response("method", { status: 405, headers: cors });
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!b.id || !(await _memberOk(env, String(b.id), b.tok))) return new Response("relogin", { status: 401, headers: cors });
      const KV = env.PLACES; if (!KV) return new Response("no-store", { status: 500, headers: cors });
      const m = String(b.img || "").match(/^data:image\/(?:jpeg|jpg|png|webp);base64,([A-Za-z0-9+/=]+)$/);
      if (!m) return new Response("bad-image", { status: 400, headers: cors });
      const b64 = m[1];
      if (b64.length > 950000) return new Response("too-large", { status: 413, headers: cors });   // ~700KB
      const key = String(b.id).replace(/[^a-zA-Z0-9]/g, "").slice(0, 24) + "_" + Date.now().toString(36);
      await KV.put("img:" + key, b64);
      return new Response(JSON.stringify({ ok: true, key: key }), { headers: { ...cors, "Content-Type": "application/json" } });
    }
    // 0-2d) 이미지 서빙 — /img?k=<key> (엣지 캐시 + 장기 캐시헤더)
    if (url.pathname.endsWith("/img")) {
      const key = (url.searchParams.get("k") || "").replace(/[^a-zA-Z0-9_]/g, "").slice(0, 40);
      const KV = env.PLACES;
      if (!key || !KV) return new Response("not found", { status: 404 });
      const cache = caches.default; const ck = new Request(url.toString());
      let hit = await cache.match(ck); if (hit) return hit;
      const b64 = await KV.get("img:" + key);
      if (!b64) return new Response("not found", { status: 404 });
      const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
      const resp = new Response(bytes, { headers: { "Content-Type": "image/jpeg", "Cache-Control": "public, max-age=31536000, immutable", "Access-Control-Allow-Origin": "*" } });
      ctx.waitUntil(cache.put(ck, resp.clone()));
      return resp;
    }

    if (url.pathname.endsWith("/suggest")) {
      const origin = req.headers.get("Origin") || "";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      const J = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return J({ error: "method" }, 405);
      if (origin && !_allowedOrigin(req, env)) return J({ error: "origin" }, 403);
      const KV = env.PLACES; if (!KV) return J({ error: "no-store" }, 500);
      let b = {}; try { b = await req.json(); } catch (e) {}
      const action = String(b.action || "submit");
      if (action === "list" || action === "approve" || action === "reject") {
        if (!env.ADMIN_KEY || String(b.adminKey || "") !== String(env.ADMIN_KEY)) return J({ error: "forbidden" }, 403);
        if (action === "list") {
          const cursor = String(b.cursor || "").slice(0, 200);
          const page = await KV.list({ prefix: "place_suggestion:", limit: 30, ...(cursor ? { cursor } : {}) });
          const items = (await Promise.all(page.keys.map((key) => KV.get(key.name, "json")))).filter(Boolean);
          return J({ items, cursor: page.list_complete ? "" : page.cursor });
        }
        const id = String(b.suggestionId || "");
        if (!/^s[0-9]{13}[a-f0-9]{8}$/.test(id)) return J({ error: "bad-id" }, 400);
        const key = "place_suggestion:" + id;
        let item = null; try { item = JSON.parse((await KV.get(key)) || "null"); } catch (e) {}
        if (!item) return J({ error: "not-found" }, 404);
        if (item.status !== "pending") return J({ error: "already-reviewed", item }, 409);
        const reviewNote = String(b.reviewNote || "").trim().slice(0, 300);
        let published = null;
        if (action === "approve") {
          const name = String(b.name || item.name || "").trim().slice(0, 80);
          const note = String(b.note == null ? item.text : b.note).trim().slice(0, 500);
          const kind = String(b.kind || item.kind);
          const lat = Number(b.lat == null ? item.lat : b.lat), lng = Number(b.lng == null ? item.lng : b.lng);
          if (!name || !Number.isFinite(lat) || !Number.isFinite(lng) || lat < 32 || lat > 40 || lng < 123 || lng > 132 || !["launch", "landing", "landmark"].includes(kind)) return J({ error: "bad-data" }, 400);
          if (kind === "landmark") {
            const types = ["보", "징검다리", "잠수교", "용치", "낮은바닥", "여울", "유명지", "탐조지", "강풍지대", "식당/카페", "주차장", "화장실", "캠핑사이트"];
            const type = String(b.type || item.type || "");
            if (!types.includes(type)) return J({ error: "bad-type" }, 400);
            let arr = []; try { arr = JSON.parse((await KV.get("obstacles")) || "[]"); } catch (e) {}
            const obsId = "suggestion:" + id;
            published = { id: obsId, lat, lng, type, name: name.slice(0, 40), note: note.slice(0, 200), img: item.img || "", suggestionId: id, t: Date.now() };
            arr = (Array.isArray(arr) ? arr : []).filter((x) => String(x.id) !== obsId);
            arr.unshift(published); if (arr.length > 500) arr.length = 500;
            await KV.put("obstacles", JSON.stringify(arr));
          } else {
            let over = {}; try { over = JSON.parse((await KV.get("placeover")) || "{}"); } catch (e) {}
            const placeId = "u" + id;
            published = { new: 1, name, memo: note, cat: "canoe", placeRole: kind, lat, lng, img: item.img || "", suggestionId: id, createdAt: Date.now() };
            over[placeId] = published;
            await KV.put("placeover", JSON.stringify(over));
            published = { id: placeId, ...published };
          }
        }
        item.status = action === "approve" ? "approved" : "rejected";
        item.review = { at: Date.now(), note: reviewNote, name: published && published.name || "", publicationId: published && published.id || "", lat: published && published.lat, lng: published && published.lng, kind: published && (published.placeRole || "landmark"), type: published && published.type || "" };
        await KV.put(key, JSON.stringify(item));
        return J({ ok: true, item, published });
      }
      if (action !== "submit") return J({ error: "bad-action" }, 400);
      const uid = String(b.id || "").slice(0, 40);
      if (!uid || !(await _memberOk(env, uid, b.tok))) return J({ error: "relogin" }, 401);
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "suggest_" + (await _uidHash(env, uid)), ip, 5)) return J({ error: "rate-limit" }, 429);
      const legacyCat = String(b.cat || "");
      const kind = String(b.kind || (legacyCat === "런칭/랜딩" ? "launch" : (legacyCat === "지형지물" || legacyCat === "기타") ? "landmark" : ""));
      const type = String(b.type || (legacyCat && kind === "landmark" ? "유명지" : ""));
      const lat = Number(b.lat), lng = Number(b.lng);
      const name = String(b.name || b.addr || "").trim().slice(0, 80);
      if (!name || !["launch", "landing", "landmark"].includes(kind) || !Number.isFinite(lat) || !Number.isFinite(lng) || lat < 32 || lat > 40 || lng < 123 || lng > 132) return J({ error: "bad-data" }, 400);
      if (kind === "landmark" && !["보", "징검다리", "잠수교", "용치", "낮은바닥", "여울", "유명지", "탐조지", "강풍지대", "식당/카페", "주차장", "화장실", "캠핑사이트"].includes(type)) return J({ error: "bad-type" }, 400);
      const member = await _memberGet(env, uid);
      const imageUrl = String(b.img || "").slice(0, 200);
      const img = new RegExp("^" + url.origin.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "/img\\?k=[A-Za-z0-9_]{1,40}$").test(imageUrl) ? imageUrl : "";
      const id = "s" + String(9999999999999 - Date.now()).padStart(13, "0") + crypto.randomUUID().replace(/-/g, "").slice(0, 8);
      const item = { id, status: "pending", kind, type: kind === "landmark" ? type : "", name, addr: String(b.addr || "").slice(0, 80), text: String(b.text || "").trim().slice(0, 200), lat, lng, img, nick: String(member && member.nick || "회원").slice(0, 20), actorId: await _memberId(env, uid), t: Date.now() };
      await KV.put("place_suggestion:" + id, JSON.stringify(item));
      const mapUrl = "https://canoe.crowdbase.kr/?pin=" + lat.toFixed(6) + "," + lng.toFixed(6);
      if (env.LOG_WEBHOOK) ctx.waitUntil(fetch(env.LOG_WEBHOOK, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ type: "suggest", notify: true, cat: kind === "landmark" ? type : kind === "launch" ? "런칭지" : "랜딩지", place: name, nick: item.nick, text: item.text + "\n카누맵에서 찍은 지점: " + mapUrl, mapUrl, lat, lng, img }),
      }).catch(function () {}));
      return J({ ok: true, id, status: "pending" });
    }

    // 0-3c-2) 거리측정 공유 — 인증된 생성자만 저장, 짧은 해시는 공개 조회
    if (url.pathname.endsWith("/measure-share")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      const J = (o, status = 200, cache = "no-store") => new Response(JSON.stringify(o), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": cache } });
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      if (!KV) return J({ ok: false, error: "no-store" }, 500);
      if (req.method === "GET") {
        const id = String(url.searchParams.get("id") || "");
        if (!/^m[0-9a-f]{20}$/.test(id)) return J({ ok: false, error: "bad-id" }, 400);
        const fixed = MEASURE_SHARE_CORRECTIONS[id];
        const stored = fixed ? JSON.stringify(fixed) : await KV.get("measure_share:" + id);
        if (!stored) return J({ ok: false, error: "not-found" }, 404);
        let record = null; try { record = JSON.parse(stored); } catch (e) {}
        const clean = normalizeMeasureShare(record);
        if (!clean) return J({ ok: false, error: "invalid-record" }, 500);
        return new Response(JSON.stringify({ ok: true, path: clean.path, km: clean.km }), { headers: { "Access-Control-Allow-Origin": "*", "Content-Type": "application/json", "Cache-Control": "public, max-age=31536000, immutable" } });
      }
      if (req.method === "POST") {
        const ip = req.headers.get("CF-Connecting-IP") || "0";
        if (await _rateLimited(env, "measure_share", ip, 20)) return J({ ok: false, error: "rate-limit" }, 429);
        let b = {}; try { b = await req.json(); } catch (e) {}
        const uid = String(b.id || "").slice(0, 40);
        const adminOk = !!env.ADMIN_KEY && _safeEqual(String(b.adminKey || ""), String(env.ADMIN_KEY));
        const memberOk = !!uid && await _memberOk(env, uid, b.tok);
        if (!adminOk && !memberOk) return J({ ok: false, error: "relogin" }, 401);
        const record = normalizeMeasureShare(b);
        if (!record) return J({ ok: false, error: "bad-measure" }, 400);
        const id = await measureShareId(record);
        await KV.put("measure_share:" + id, JSON.stringify({ ...record, createdAt: Date.now() }));
        return J({ ok: true, id });
      }
      return J({ ok: false, error: "method" }, 405);
    }

    // 0-3d-0) 관리자 전용 코스 현황 — 목록에는 경로 좌표·원본 회원 ID를 내보내지 않는다.
    if (url.pathname.endsWith("/admin-courses")) {
      const origin = req.headers.get("Origin") || "";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      const J = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return J({ ok: false, error: "method" }, 405);
      if (!origin || !_allowedOrigin(req, env)) return J({ ok: false, error: "origin" }, 403);
      const ip = req.headers.get("CF-Connecting-IP") || "0";
      if (await _rateLimited(env, "admin_courses", ip, 20)) return J({ ok: false, error: "rate-limit" }, 429);
      let b = {}; try { b = await req.json(); } catch (e) {}
      if (!env.ADMIN_KEY || !_safeEqual(String(b.key || ""), String(env.ADMIN_KEY))) return J({ ok: false, error: "forbidden" }, 403);
      const KV = env.PLACES; if (!KV) return J({ ok: false, error: "no-store" }, 500);
      let stored = []; try { stored = JSON.parse((await KV.get("courses")) || "[]"); } catch (e) {}
      const courses = (Array.isArray(stored) ? stored : []).filter((c) => c && typeof c === "object");
      const owners = new Map();
      const rows = await Promise.all(courses.map(async (raw) => {
        const owner = String(raw.owner || ""), isAdmin = owner === "admin";
        const ownerId = isAdmin ? "admin" : owner ? await _memberId(env, owner) : "unknown";
        const nickname = String(raw.nick || "").trim().slice(0, 20);
        const entry = owners.get(ownerId) || { ownerId, nickname: nickname || (isAdmin ? "관리자" : "이름 없음"), count: 0, lastAt: 0, role: isAdmin ? "admin" : owner ? "member" : "unknown" };
        entry.count++;
        if (Number(raw.t || raw.id) > entry.lastAt) { entry.lastAt = Number(raw.t || raw.id) || 0; if (nickname) entry.nickname = nickname; }
        owners.set(ownerId, entry);
        return { id: String(raw.id || "").slice(0, 24), name: String(applyCourseCorrection(raw).name || "코스").slice(0, 80), km: Number(raw.km) || 0,
          ownerId, nickname: nickname || (isAdmin ? "관리자" : "이름 없음"), role: entry.role,
          createdAt: Number(raw.t || raw.id) || 0, updatedAt: Number(raw.updatedAt || raw.t || raw.id) || 0 };
      }));
      const scope = ["all", "member", "admin"].includes(String(b.scope)) ? String(b.scope) : "all";
      const query = String(b.q || "").trim().toLocaleLowerCase("ko-KR").slice(0, 50);
      const matching = rows.filter((row) => (scope === "all" || row.role === scope) && (!query || [row.name, row.nickname, row.ownerId].some((value) => value.toLocaleLowerCase("ko-KR").includes(query))));
      matching.sort((a, b2) => b2.updatedAt - a.updatedAt || b2.createdAt - a.createdAt);
      const offset = Math.min(100000, Math.max(0, Math.floor(Number(b.offset) || 0)));
      const limit = Math.min(50, Math.max(1, Math.floor(Number(b.limit) || 30)));
      const ownerList = [...owners.values()].filter((x) => x.role === "member").sort((a, b2) => b2.count - a.count || b2.lastAt - a.lastAt);
      return J({ ok: true, summary: { total: rows.length, admin: rows.filter((x) => x.role === "admin").length,
        member: rows.filter((x) => x.role === "member").length, memberOwners: ownerList.length, unknown: rows.filter((x) => x.role === "unknown").length },
        owners: ownerList, matched: matching.length, items: matching.slice(offset, offset + limit), nextOffset: offset + limit < matching.length ? offset + limit : null });
    }

    // 0-3d) 코스 등록(관리자) — 거리측정 경로를 코스로. KV "courses"
    if (url.pathname.endsWith("/courses") || url.pathname.endsWith("/course")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (s) => new Response(s, { headers: { ...cors, "Content-Type": "application/json" } });
      if (req.method === "GET") {
        if (url.searchParams.get("hidden")) { const h = KV ? await KV.get("course_hidden") : null; return new Response(h || "[]", { headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=60" } }); }   // 정적 코스 숨김 cid 목록
        if (url.searchParams.get("over")) { const o = KV ? await KV.get("course_over") : null; return new Response(o || "{}", { headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=60" } }); }   // 정적 코스 이름/분류/거리 오버라이드
        const d = KV ? await KV.get("courses") : null;
        let arr = []; try { arr = JSON.parse(d || "[]"); } catch (e) {}
        arr = (Array.isArray(arr) ? arr : []).map((c)=>normalizeExpedition(applyCourseCorrection(c),"k"+(c&&c.id)));
        const sharedId = String(url.searchParams.get("shared") || "").replace(/^k/, "").slice(0, 24);
        if (sharedId) {
          const shared = arr.find((x) => String(x.id) === sharedId);
          return new Response(JSON.stringify(shared ? [shared] : []), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "public, max-age=60" } });
        }
        if (url.searchParams.get("expedition") || url.searchParams.get("featured")) {
          const uid = (url.searchParams.get("uid") || "").slice(0, 40);
          const userOk = !!uid && await _memberOk(env, uid, url.searchParams.get("tok"));
          if (!userOk) return J("[]");
          arr = arr.filter((x) => String(x.owner || "") === "admin" && (
            /^(?:마이카누\s+)?엑스페디션/.test(String(x.name || "")) ||
            (!!url.searchParams.get("featured") && (isSoyangTraverseCourse(x) || /^번버리(?: 픽|Pick)(?=\s|$)/.test(String(x.name || ""))))
          ));
          return new Response(JSON.stringify(arr), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
        }
        if (url.searchParams.get("selectable") || url.searchParams.get("diary-course")) {
          const uid = (url.searchParams.get("uid") || "").slice(0, 40);
          if (!uid || !(await _memberOk(env, uid, url.searchParams.get("tok")))) return J("[]");
          arr = arr.filter((x) => String(x.owner || "") === "admin" || String(x.owner || "") === uid);
          const selectedId = String(url.searchParams.get("diary-course") || "").replace(/^k/, "");
          const result = selectedId ? arr.filter((x) => String(x.id) === selectedId)
            : arr.map((x) => ({ id: x.id, name: x.name, km: x.km, owner: x.owner, pointCount: Array.isArray(x.coords) ? x.coords.length : 0 }));
          return new Response(JSON.stringify(result), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
        }
        if (url.searchParams.get("mine")) {
          const adminOk = !!env.ADMIN_KEY && String(req.headers.get("X-Admin-Key") || "") === String(env.ADMIN_KEY);
          const uid = (url.searchParams.get("uid") || "").slice(0, 40);
          const userOk = !!uid && await _memberOk(env, uid, url.searchParams.get("tok"));
          if (!adminOk && !userOk) return J("[]");
          arr = arr.filter((x) => {
            const owner = String(x.owner || "");
            return (adminOk && owner === "admin") || (userOk && owner === uid);
          });
          return new Response(JSON.stringify(arr), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
        }
        return new Response("[]", { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "public, max-age=60" } });
      }
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        if (!KV) return new Response("no-store", { status: 500, headers: cors });
        const clearCourseCache = () => {
          const base = url.origin + url.pathname.replace(/\/course(?:s)?$/, "");
          return Promise.all([
            base + "/courses",
            base + "/course?over=1",
            base + "/course?hidden=1",
          ].map((u) => caches.default.delete(new Request(u, { method: "GET" }))));
        };
        const uid = String(b.id || "").slice(0, 40);
        const tokOk = uid && (await _memberOk(env, uid, b.tok));
        const adminOk = !!env.ADMIN_KEY && String(b.adminKey) === String(env.ADMIN_KEY);
        const ownerEditOk = async (courseId) => {
          const arr0 = JSON.parse((await KV.get("courses")) || "[]");
          const it = arr0.find((x) => String(x.id) === String(courseId));
          return !!(it && uid && String(it.owner || "") === uid && tokOk);
        };
        if (b.action === "hidestatic" || b.action === "unhidestatic") {   // 정적(임베드) 코스 숨김/복원 — KV "course_hidden"
          if (!adminOk) return new Response("forbidden", { status: 403, headers: cors });
          const cid = String(b.cid || "").slice(0, 20); if (!cid) return new Response("bad", { status: 400, headers: cors });
          let hid = []; try { hid = JSON.parse((await KV.get("course_hidden")) || "[]"); } catch (e) {}
          hid = hid.filter((x) => String(x) !== cid);
          if (b.action === "hidestatic") hid.push(cid);
          await KV.put("course_hidden", JSON.stringify(hid));
          ctx.waitUntil(clearCourseCache());
          return J(JSON.stringify({ ok: true }));
        }
        if (b.action === "editstatic") {   // 정적 코스 원본 GeoJSON 비파괴, KV 오버라이드
          if (!adminOk) return new Response("forbidden", { status: 403, headers: cors });
          const cid = String(b.cid || "").slice(0, 20); if (!cid) return new Response("bad", { status: 400, headers: cors });
          let over = {}; try { over = JSON.parse((await KV.get("course_over")) || "{}"); } catch (e) {}
          const name = String(b.name || "").slice(0, 80);
          const km = Number(b.km);
          const color = /^#[0-9a-f]{6}$/i.test(String(b.color || "")) ? String(b.color).toLowerCase() : "";
          if (!name && !Number.isFinite(km)) delete over[cid];
          else {
            over[cid] = over[cid] || {};
            if (name) over[cid].name = name;
            if (Number.isFinite(km)) over[cid].km = km;
            if (color) over[cid].color = color;
            if (b.waterType != null) over[cid].waterType = _courseWaterValue(b.waterType);
            if (b.travelMode != null) over[cid].travelMode = _courseTravelValue(b.travelMode);
            if (b.coords != null) {
              const coords = Array.isArray(b.coords) ? b.coords.map((p) => [Number(p && p[0]), Number(p && p[1])]) : [];
              if (coords.length < 2 || coords.length > 5000 || coords.some((p) => !Number.isFinite(p[0]) || !Number.isFinite(p[1]) || Math.abs(p[0]) > 90 || Math.abs(p[1]) > 180)) return new Response("bad", { status: 400, headers: cors });
              over[cid].coords = coords;
            }
            if (b.segments != null) over[cid].segments = Array.isArray(b.segments) ? b.segments.slice(0, 40).map(_courseSegmentValue) : [];
            over[cid].updatedAt = Date.now();
          }
          await KV.put("course_over", JSON.stringify(over));
          ctx.waitUntil(clearCourseCache());
          return J(JSON.stringify({ ok: true }));
        }
        let arr = []; try { arr = JSON.parse((await KV.get("courses")) || "[]"); } catch (e) {}
        arr = Array.isArray(arr) ? arr : [];
        if (b.action !== "transfer-expedition12") arr = arr.map(applyCourseCorrection);
        let savedCourse = null;
        if (b.action === "transfer-expedition12") {
          if (!adminOk || !_safeEqual(String(b.adminKey || ""), String(env.ADMIN_KEY || ""))) return new Response("forbidden", { status: 403, headers: cors });
          if (!req.headers.get("Origin") || !_allowedOrigin(req, env)) return new Response("origin", { status: 403, headers: cors });
          const courseId = String(b.courseId || ""), ownerId = String(b.ownerId || "");
          if (!/^\d{13}$/.test(courseId) || !/^[0-9a-f]{16}$/.test(ownerId)) return new Response("bad", { status: 400, headers: cors });
          const matches = arr.filter((it) => String(it && it.id) === courseId);
          if (matches.length !== 1) return new Response("course-conflict", { status: 409, headers: cors });
          const it = matches[0], originalOwner = String(it.owner || "");
          if (!originalOwner || originalOwner === "admin" || await _memberId(env, originalOwner) !== ownerId ||
              String(it.nick || "").trim() !== "번버리" || !/^(?:마이카누\s+)?엑스페디션\s*#\s*12(?!\d)/.test(String(it.name || "")) ||
              String(it.name || "") !== String(b.expectedName || "")) return new Response("course-conflict", { status: 409, headers: cors });
          const at = Date.now(), auditKey = "course_transfer:" + at + ":" + courseId;
          await KV.put(auditKey, JSON.stringify({ at, courseId, ownerId, before: it }));
          it.owner = "admin";
          await KV.put("courses", JSON.stringify(arr));
          ctx.waitUntil(clearCourseCache());
          return new Response(JSON.stringify({ ok: true, courseId, count: 1 }), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
        } else if (b.action === "listmine") {
          if (!adminOk) return new Response("forbidden", { status: 403, headers: cors });
          const userOk = !!uid && tokOk;
          arr = arr.filter((x) => {
            const owner = String(x.owner || "");
            return owner === "admin" || (userOk && owner === uid);
          });
          return new Response(JSON.stringify(arr), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "private, no-store" } });
        } else if (b.action === "delete" || b.action === "deleteuser") {
          if (!adminOk && !(await ownerEditOk(b.courseId))) return new Response("forbidden", { status: 403, headers: cors });
          arr = arr.filter((x) => String(x.id) !== String(b.courseId));
        } else if (b.action === "edit" || b.action === "edituser") {
          const it = arr.find((x) => String(x.id) === String(b.courseId));
          if (!it) return new Response("notfound", { status: 404, headers: cors });
          if (!adminOk && !(uid && String(it.owner || "") === uid && tokOk)) return new Response("forbidden", { status: 403, headers: cors });
          it.name = String(b.name || it.name || "코스").slice(0, 80);
          if (b.km != null) it.km = Number(b.km) || 0;
          if (/^#[0-9a-f]{6}$/i.test(String(b.color || ""))) it.color = String(b.color).toLowerCase();
          if (b.waterType != null) it.waterType = _courseWaterValue(b.waterType);
          if (b.travelMode != null) it.travelMode = _courseTravelValue(b.travelMode);
          if (b.coords != null) {
            const coords = Array.isArray(b.coords) ? b.coords.slice(0, 5000).map((p) => [Number(p && p[0]), Number(p && p[1])]) : [];
            if (coords.length < 2 || coords.some((p) => !Number.isFinite(p[0]) || !Number.isFinite(p[1]) || Math.abs(p[0]) > 90 || Math.abs(p[1]) > 180)) return new Response("bad", { status: 400, headers: cors });
            it.coords = coords;
          }
          if (b.segments != null) it.segments = Array.isArray(b.segments) ? b.segments.slice(0, 40).map(_courseSegmentValue) : [];
          it.updatedAt = Date.now();
          savedCourse = it;
        } else if (b.action === "add" || b.action === "adduser" || !b.action) {
          const coords = Array.isArray(b.coords) ? b.coords.slice(0, 5000) : [];
          if (coords.length < 2) return new Response("bad", { status: 400, headers: cors });
          if (!adminOk && !(uid && tokOk)) return new Response("relogin", { status: 401, headers: cors });
          const clientId = String(b.clientId || "").replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 64);
          const owner = adminOk ? "admin" : uid;
          const existing = clientId ? arr.find((x) => String(x.owner || "") === String(owner) && String(x.clientId || "") === clientId) : null;
          if (existing) return J(JSON.stringify({ ok: true, course: existing, duplicate: true }));
          const segments = Array.isArray(b.segments) ? b.segments.slice(0, 40).map(_courseSegmentValue) : [];
          const now = Date.now();
          const color = /^#[0-9a-f]{6}$/i.test(String(b.color || "")) ? String(b.color).toLowerCase() : "";
          savedCourse = { id: now, name: String(b.name || "코스").slice(0, 80), color: color, waterType: _courseWaterValue(b.waterType), travelMode: _courseTravelValue(b.travelMode), coords: coords, km: Number(b.km) || 0, segments: segments, t: now, owner: owner, nick: String(b.nick || "").slice(0, 20), clientId: clientId };
          arr.unshift(savedCourse);
          if (arr.length > 200) arr = arr.slice(0, 200);
        } else {
          return new Response("bad", { status: 400, headers: cors });
        }
        await KV.put("courses", JSON.stringify(arr));
        ctx.waitUntil(clearCourseCache());
        return J(JSON.stringify({ ok: true, course: savedCourse }));
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-3g) 별점(장소/코스) — KV "rate_<target>" = {uid:별점}
    if (url.pathname.endsWith("/rate")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (o) => new Response(JSON.stringify(o), { headers: { ...cors, "Content-Type": "application/json" } });
      if (!KV) return new Response("no-store", { status: 500, headers: cors });
      if (req.method === "GET") {
        let uid = (url.searchParams.get("uid") || "").slice(0, 40);
        if (uid && !(await _memberOk(env, uid, url.searchParams.get("tok")))) uid = "";   // 무효/비활성 회원이면 내 별점만 비표시
        const targets = (url.searchParams.get("targets") || "").split(",").filter(Boolean).slice(0, 30);
        const out = {};
        for (const t of targets) {
          const key = "rate_" + t.slice(0, 60);
          let m = {}; try { m = JSON.parse((await KV.get(key)) || "{}"); } catch (e) {}
          const vals = Object.values(m).map(Number).filter((v) => v >= 1 && v <= 5);
          out[t] = { n: vals.length, avg: vals.length ? Math.round(vals.reduce((a, b) => a + b, 0) / vals.length * 10) / 10 : 0, my: (uid && m[uid]) || 0 };
        }
        return J(out);
      }
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        const uid = String(b.id || "").slice(0, 40); const t = String(b.target || "").slice(0, 60);
        const stars = Math.round(Number(b.stars));
        if (!uid || !t || !(stars >= 1 && stars <= 5)) return new Response("bad", { status: 400, headers: cors });
        if (!(await _memberOk(env, uid, b.tok))) return new Response("relogin", { status: 401, headers: cors });
        const key = "rate_" + t;
        let m = {}; try { m = JSON.parse((await KV.get(key)) || "{}"); } catch (e) {}
        m[uid] = stars;
        await KV.put(key, JSON.stringify(m));
        const vals = Object.values(m).map(Number).filter((v) => v >= 1 && v <= 5);
        return J({ ok: true, n: vals.length, avg: Math.round(vals.reduce((a, b) => a + b, 0) / vals.length * 10) / 10, my: stars });
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-3h) 즐겨찾기 — KV "favs_<uid>" = [{t,n,k}] (target, 이름, 종류 p/c)
    if (url.pathname.endsWith("/fav")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (o) => new Response(JSON.stringify(o), { headers: { ...cors, "Content-Type": "application/json" } });
      if (!KV) return new Response("no-store", { status: 500, headers: cors });
      if (req.method === "GET") {
        const uid = (url.searchParams.get("uid") || "").slice(0, 40);
        if (!uid || !(await _memberOk(env, uid, url.searchParams.get("tok")))) return J([]);   // 현재 회원 본인만 열람
        let a = []; try { a = JSON.parse((await KV.get("favs_" + uid)) || "[]"); } catch (e) {}
        return J(a);
      }
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        const uid = String(b.id || "").slice(0, 40); const t = String(b.target || "").slice(0, 60);
        if (!uid || !t) return new Response("bad", { status: 400, headers: cors });
        if (!(await _memberOk(env, uid, b.tok))) return new Response("relogin", { status: 401, headers: cors });
        let a = []; try { a = JSON.parse((await KV.get("favs_" + uid)) || "[]"); } catch (e) {}
        a = a.filter((x) => x && x.t !== t);
        if (b.on) a.unshift({ t: t, n: String(b.name || "").slice(0, 60), k: String(b.kind || "p").slice(0, 1), lat: Number(b.lat) || null, lng: Number(b.lng) || null });
        if (a.length > 200) a = a.slice(0, 200);
        await KV.put("favs_" + uid, JSON.stringify(a));
        return J({ ok: true, n: a.length });
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-3i) 패들링 스쿨 사용자 상태 — 사용자당 KV 1건
    if (url.pathname.endsWith("/paddling-state")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
      if (!KV) return J({ ok: false, error: "no-store" }, 500);
      if (req.method === "GET") {
        const uid = String(url.searchParams.get("uid") || "").slice(0, 40);
        if (!uid || !(await _memberOk(env, uid, url.searchParams.get("tok")))) return J({ ok: false, error: "relogin" }, 401);
        let state = {}; try { state = JSON.parse((await KV.get("paddling_" + uid)) || "{}"); } catch (e) {}
        return J({ ok: true, favorites: state.favorites || [], recent: state.recent || [], progress: state.progress || {} });
      }
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        const uid = String(b.id || "").slice(0, 40);
        if (!uid || !(await _memberOk(env, uid, b.tok))) return J({ ok: false, error: "relogin" }, 401);
        const clean = (a, max) => [...new Set((Array.isArray(a) ? a : []).map((x) => String(x).slice(0, 60)).filter(Boolean))].slice(0, max);
        const progress = {};
        if (b.progress && typeof b.progress === "object" && !Array.isArray(b.progress)) {
          for (const [key, value] of Object.entries(b.progress).slice(0, 100)) {
            const safeKey = String(key).toLowerCase().replace(/[^a-z0-9-]/g, "").slice(0, 60);
            if (safeKey && (value === "doing" || value === "done")) progress[safeKey] = value;
          }
        }
        const state = { favorites: clean(b.favorites, 100), recent: clean(b.recent, 20), progress, updated: Date.now() };
        await KV.put("paddling_" + uid, JSON.stringify(state));
        return J({ ok: true });
      }
      return J({ ok: false, error: "method" }, 405);
    }

    // 0-3f) 수위 조회 — HRFCO 프록시(키는 Secret HRFCO_KEY), KV 캐시 10분
    if (url.pathname.endsWith("/waterlevel")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (!env.HRFCO_KEY) return new Response(JSON.stringify({ err: "nokey" }), { status: 503, headers: { ...cors, "Content-Type": "application/json" } });
      const obs = (url.searchParams.get("obs") || "").replace(/[^0-9,]/g, "").slice(0, 200);
      if (!obs) return new Response("bad", { status: 400, headers: cors });
      const KV = env.PLACES;
      const out = {};
      for (const cd of obs.split(",").filter(Boolean).slice(0, 12)) {
        const ck = "wl_" + cd;
        let v = KV ? await KV.get(ck) : null;
        if (!v) {
          try {
            const r = await fetch(`https://api.hrfco.go.kr/${env.HRFCO_KEY}/waterlevel/list/10M/${cd}.json`);
            const j = await r.json();
            const rec = (j.content || [])[0];
            if (rec) v = JSON.stringify({ wl: rec.wl, t: rec.ymdhm });
          } catch (e) {}
          if (v && KV) await KV.put(ck, v, { expirationTtl: 600 });
        }
        if (v) { try { out[cd] = JSON.parse(v); } catch (e) {} }
      }
      return new Response(JSON.stringify(out), { headers: { ...cors, "Content-Type": "application/json" } });
    }

    // 0-3e) 지형지물(보/징검다리/잠수교/용치/낮은바닥/여울/통과지점/유명지/강풍지대/식당·카페/캠핑사이트) — 관리자. KV "obstacles"
    if (url.pathname.endsWith("/obstacles") || url.pathname.endsWith("/obstacle")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (s) => new Response(s, { headers: { ...cors, "Content-Type": "application/json" } });
      if (req.method === "GET") {
        let arr = []; try { arr = JSON.parse((KV && await KV.get("obstacles")) || "[]"); } catch (e) {}
        const publicItems = (Array.isArray(arr) ? arr : []).filter((x) => x && !["캠핑사이트", "계곡"].includes(x.type));
        return new Response(JSON.stringify(publicItems), { headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store" } });
      }
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        if (!KV) return new Response("no-store", { status: 500, headers: cors });
        const TYPES = ["보", "징검다리", "잠수교", "용치", "낮은바닥", "여울", "바위지대", "통과지점", "유명지", "탐조지", "강풍지대", "식당/카페", "주차장", "화장실", "캠핑사이트", "계곡", "육로"];
        const cleanKakaoUrl = (value) => {
          const raw = String(value || "").trim(); if (!raw) return "";
          try {
            const u = new URL(raw), h = u.hostname.toLowerCase();
            if ((u.protocol === "https:" || u.protocol === "http:") && (h === "map.kakao.com" || h === "place.map.kakao.com" || h === "kko.to")) { u.protocol = "https:"; return u.href.slice(0, 500); }
            return "";
          } catch (e) { return ""; }
        };
        const hasKakaoUrlInput = b.kakaoUrl != null;
        const rawKakaoUrl = String(b.kakaoUrl || "").trim(), kakaoUrl = cleanKakaoUrl(rawKakaoUrl);
        if (rawKakaoUrl && !kakaoUrl) return new Response("bad-kakao-url", { status: 400, headers: cors });
        let arr = []; try { arr = JSON.parse((await KV.get("obstacles")) || "[]"); } catch (e) {}
        if (b.action === "list-admin") {
          if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
          return new Response(JSON.stringify(arr), { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" } });
        }
        let created = null;
        const clearKakaoMatch = (it) => {
          delete it.kakaoPlaceId; delete it.kakaoPlaceName; delete it.kakaoMatchDistance; delete it.kakaoMatchedAt;
        };
        const syncKakaoPlace = async (it, previousUrl) => {
          if (it.type !== "식당/카페") { it.kakaoUrl = ""; clearKakaoMatch(it); return; }
          const prior = cleanKakaoUrl(previousUrl), chosen = hasKakaoUrlInput ? kakaoUrl : prior;
          if (chosen) { it.kakaoUrl = chosen; if (hasKakaoUrlInput && chosen !== prior) clearKakaoMatch(it); return; }
          it.kakaoUrl = ""; clearKakaoMatch(it);
          const matched = await _matchKakaoPlace(env, it.name, it.lat, it.lng);
          if (matched) Object.assign(it, matched);
        };
        const seedAdd = b.action === "add" && String(b.obsId || "").startsWith("weir:") && (!b.type || b.type === "보");
        if (!seedAdd && (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY))) return new Response("forbidden", { status: 403, headers: cors });
        let walkingGeometry = null;
        if (b.action !== "delete") {
          const existing = arr.find((x) => String(x.id) === String(b.obsId));
          const type = TYPES.includes(b.type) ? b.type : (existing?.type || "보");
          if (type === "육로") {
            const geometry = b.geometry ?? existing?.geometry;
            const lines = geometry?.type === "LineString" ? [geometry.coordinates]
              : geometry?.type === "MultiLineString" ? geometry.coordinates : null;
            if (!Array.isArray(lines) || !lines.length || lines.length > 500) return new Response("bad-trail-geometry", { status: 400, headers: cors });
            let count = 0;
            const coordinates = [];
            for (const line of lines) {
              if (!Array.isArray(line) || line.length < 2) return new Response("bad-trail-geometry", { status: 400, headers: cors });
              count += line.length;
              if (count > 20000) return new Response("trail-too-large", { status: 400, headers: cors });
              const clean = [];
              for (const point of line) {
                if (!Array.isArray(point) || point.length < 2 || !Number.isFinite(point[0]) || !Number.isFinite(point[1]) || Math.abs(point[0]) > 180 || Math.abs(point[1]) > 85) return new Response("bad-trail-coordinate", { status: 400, headers: cors });
                clean.push([point[0], point[1]]);
              }
              coordinates.push(clean);
            }
            walkingGeometry = { type: "MultiLineString", coordinates };
          }
        }
        if (b.action === "delete") {
          let it = arr.find((x) => String(x.id) === String(b.obsId));
          if (!it && String(b.obsId || "").startsWith("trail:")) {
            it = { id: String(b.obsId), type: "육로" };
            arr.unshift(it);
          }
          if (it && /^(weir:|trail:)/.test(String(b.obsId || ""))) {
            it.del = true;
            it.t = Date.now();
          } else {
            arr = arr.filter((x) => String(x.id) !== String(b.obsId));
          }
        } else if (b.action === "edit") {
          let it = arr.find((x) => String(x.id) === String(b.obsId));
          if (!it && String(b.obsId || "").trim()) {
            it = { id: String(b.obsId), lat: null, lng: null, type: "보", note: "", name: "", t: Date.now() };
            arr.unshift(it);
          }
          if (!it) return new Response("notfound", { status: 404, headers: cors });
          const previousKakaoUrl = it.kakaoUrl;
          if (it.del) delete it.del;
          if (b.type && TYPES.indexOf(b.type) >= 0) it.type = b.type;
          if (b.note != null) it.note = String(b.note).slice(0, 200);
          if (b.name != null) it.name = String(b.name).slice(0, 40);
          if (b.lat != null && b.lng != null) { it.lat = Number(b.lat); it.lng = Number(b.lng); }
          await syncKakaoPlace(it, previousKakaoUrl);
          created = it;
        } else if (b.action === "add" && String(b.obsId || "").trim()) {
          const lat = Number(b.lat), lng = Number(b.lng);
          if (!isFinite(lat) || !isFinite(lng)) return new Response("bad", { status: 400, headers: cors });
          const id = String(b.obsId).trim();
          let it = arr.find((x) => String(x.id) === id);
          if (it) {
            if (it.del) delete it.del;
            if (b.type && TYPES.indexOf(b.type) >= 0) it.type = b.type;
            it.note = String(b.note || "").slice(0, 200);
            it.name = String(b.name || "").slice(0, 40);
            it.lat = lat; it.lng = lng;
            await syncKakaoPlace(it, "");
            created = it;
          } else {
            created = { id: id, lat: lat, lng: lng, type: TYPES.indexOf(b.type) >= 0 ? b.type : "보", note: String(b.note || "").slice(0, 200), name: String(b.name || "").slice(0, 40), kakaoUrl: "", t: Date.now() };
            await syncKakaoPlace(created, "");
            arr.unshift(created);
          }
        } else {
          const lat = Number(b.lat), lng = Number(b.lng);
          if (!isFinite(lat) || !isFinite(lng)) return new Response("bad", { status: 400, headers: cors });
          const type = TYPES.indexOf(b.type) >= 0 ? b.type : "보";
          created = { id: String(b.obsId || Date.now()), lat: lat, lng: lng, type: type, note: String(b.note || "").slice(0, 200), name: String(b.name || "").slice(0, 40), kakaoUrl: "", t: Date.now() };
          await syncKakaoPlace(created, "");
          arr.unshift(created);
          if (arr.length > 500) arr = arr.slice(0, 500);
        }
        if (created) {
          if (walkingGeometry) {
            created.geometry = walkingGeometry;
            const points = walkingGeometry.coordinates.flat();
            const xs = points.map((point) => point[0]), ys = points.map((point) => point[1]);
            created.lng = (Math.min(...xs) + Math.max(...xs)) / 2;
            created.lat = (Math.min(...ys) + Math.max(...ys)) / 2;
          } else delete created.geometry;
        }
        await KV.put("obstacles", JSON.stringify(arr));
        return J(JSON.stringify({ ok: true, obstacle: created }));
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-3c) 공지사항 게시판 (관리자 글 + 사용자 답글). KV "notices"
    if (url.pathname.endsWith("/notices")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      const KV = env.PLACES;
      const J = (s) => new Response(s, { headers: { ...cors, "Content-Type": "application/json" } });
      if (req.method === "GET") {
        const d = KV ? await KV.get("notices") : null;
        return new Response(d || "[]", { headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store" } });
      }
      if (req.method === "POST") {
        let b = {}; try { b = await req.json(); } catch (e) {}
        if (!KV) return new Response("no-store", { status: 500, headers: cors });
        let arr = []; try { arr = JSON.parse((await KV.get("notices")) || "[]"); } catch (e) {}
        const action = b.action || "";
        if (action === "post" || action === "delete" || action === "edit") {
          if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
          if (action === "post") {
            arr.unshift({ id: Date.now(), title: String(b.title || "").slice(0, 80), body: String(b.body || "").slice(0, 2000), t: Date.now(), replies: [] });
            if (arr.length > 200) arr = arr.slice(0, 200);
          } else if (action === "edit") {
            const nt = arr.find((x) => String(x.id) === String(b.noticeId));
            if (!nt) return new Response("bad", { status: 400, headers: cors });
            nt.title = String(b.title || "").slice(0, 80);
            nt.body = String(b.body || "").slice(0, 2000);
            nt.edited = Date.now();
          } else {
            arr = arr.filter((x) => String(x.id) !== String(b.noticeId));
          }
        } else if (action === "replyDelete") {
          if (!env.ADMIN_KEY || String(b.adminKey) !== String(env.ADMIN_KEY)) return new Response("forbidden", { status: 403, headers: cors });
          const nt = arr.find((x) => String(x.id) === String(b.noticeId));
          if (!nt || !Array.isArray(nt.replies)) return new Response("bad", { status: 400, headers: cors });
          const ri = nt.replies.findIndex((r) => String(r.t) === String(b.replyT));
          if (ri >= 0) nt.replies.splice(ri, 1);
        } else if (action === "reply") {
          if (!b.id) return new Response("forbidden", { status: 403, headers: cors });
          const nt = arr.find((x) => String(x.id) === String(b.noticeId));
          if (!nt) return new Response("bad", { status: 400, headers: cors });
          const text = String(b.text || "").trim().slice(0, 300);
          if (!text) return new Response("bad", { status: 400, headers: cors });
          nt.replies = nt.replies || [];
          nt.replies.push({ nick: String(b.nick || "익명").slice(0, 20), text: text, t: Date.now() });
        } else return new Response("action", { status: 400, headers: cors });
        await KV.put("notices", JSON.stringify(arr));
        return J(JSON.stringify({ ok: true, notices: arr }));
      }
      return new Response("method", { status: 405, headers: cors });
    }

    // 0-4a) 비공개 카누잉 다이어리 — 기존 투어와 연결하거나 GPX/수기로 작성
    if (url.pathname.endsWith("/diary") || url.pathname.endsWith("/diaries") || url.pathname.endsWith("/diary-import")) {
      return handleDiaryApi(req, env, url, _memberOk);
    }

    // 0-4) 카누잉 트립 기록 (KV: trip:<id>, utrips:<uid>, feed, board)
    {
      const tp = url.pathname;
      if (tp.endsWith("/trips") || tp.endsWith("/trip") || tp.endsWith("/feed") || tp.endsWith("/board")) {
        const origin = req.headers.get("Origin") || "*";
        const cors = {
          "Access-Control-Allow-Origin": origin,
          "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
          "Access-Control-Allow-Headers": "Content-Type",
        };
        if (req.method === "OPTIONS") return new Response(null, { headers: cors });
        const KV = env.PLACES;
        const J = (s) => new Response(s, { headers: { ...cors, "Content-Type": "application/json" } });
        const TXT = (s, st) => new Response(s, { status: st || 200, headers: cors });

        if (tp.endsWith("/trips")) {            // 내 트립 목록(본인만 — 토큰 필수)
          const uid = url.searchParams.get("uid") || "";
          if (!uid || !(await _memberOk(env, uid, url.searchParams.get("tok")))) return J("[]");
          const data = KV ? await KV.get("utrips:" + uid) : null;
          return J(data || "[]");
        }
        if (tp.endsWith("/feed")) {             // 공유 트립 목록(uid 비노출)
          let feed = []; try { feed = JSON.parse((KV ? await KV.get("feed") : null) || "[]"); } catch (e) {}
          return J(JSON.stringify(feed.map((x) => ({ id: x.id, nick: x.nick, title: x.title, distKm: x.distKm,
            durSec: x.durSec, restSec: x.restSec || 0, start: x.start, estimated: !!x.estimated, recordVersion: x.recordVersion || 1, courseName: x.courseName || "",
            courseProgress: Math.max(0, Math.min(100, Number(x.courseProgress) || 0)) }))));
        }
        if (tp.endsWith("/board")) {            // 랭킹(uid → 가명 해시, 본인 행은 me 표시)
          let obj = {};
          try { obj = JSON.parse((KV ? await KV.get("board_measured_v2") : null) || "{}"); } catch (e) {}
          let me = url.searchParams.get("uid") || "";
          if (me && !(await _memberOk(env, me, url.searchParams.get("tok")))) me = "";
          const arr = [];
          for (const k of Object.keys(obj)) {
            arr.push({ h: await _uidHash(env, k), nick: obj[k].nick, totalKm: obj[k].totalKm, trips: obj[k].trips, me: String(k) === String(me) });
          }
          arr.sort((a, b) => b.totalKm - a.totalKm);
          return J(JSON.stringify(arr.slice(0, 50)));
        }
        // /trip
        if (req.method === "GET") {             // 트립 1건(공유 = 공개 / 비공유 = 소유자 토큰 필수)
          const id = url.searchParams.get("id") || "", viewer = url.searchParams.get("viewer") || "";
          const t = KV ? await KV.get("trip:" + id) : null;
          if (!t) return TXT("not found", 404);
          const trip = JSON.parse(t);
          if (!trip.shared) {
            const ok = String(viewer) === String(trip.uid) && (await _memberOk(env, viewer, url.searchParams.get("tok")));
            if (!ok) return TXT("forbidden", 403);
          }
          return J(t);
        }
        if (req.method === "POST") {
          let b = {};
          try { b = await req.json(); } catch (e) {}
          const action = b.action || "save";
          if (!b.id) return TXT("forbidden", 403);
          const isAdminReq = !!env.ADMIN_KEY && String(b.adminKey) === String(env.ADMIN_KEY);
          if (!isAdminReq && !(await _memberOk(env, String(b.id), b.tok))) return TXT("relogin", 401);
          if (!KV) return TXT("no-store", 500);

          if (action === "save") {
            const legacyEstimate = !!b.estimated && Array.isArray(b.gpsTrack) && b.gpsTrack.length >= 2 && !Array.isArray(b.estimatedTrack);
            const sourceTrack = legacyEstimate ? b.gpsTrack : b.track;
            if (!Array.isArray(sourceTrack) || sourceTrack.length < 2 || sourceTrack.length > 5000) return TXT("bad track", 400);
            const track = sourceTrack.map((p) => Array.isArray(p) ? [Number(p[0]), Number(p[1]), Number(p[2])] : []);
            if (track.some((p) => p.length !== 3 || !Number.isFinite(p[0]) || !Number.isFinite(p[1]) || !Number.isFinite(p[2]) || Math.abs(p[0]) > 90 || Math.abs(p[1]) > 180 || p[2] <= 0)) return TXT("bad track", 400);
            for (let i = 1; i < track.length; i++) if (track[i][2] < track[i - 1][2]) return TXT("bad time", 400);
            const breaks = Array.isArray(b.breaks) ? b.breaks.slice(0, 200).map(Number).filter((x) => Number.isInteger(x) && x > 0 && x < track.length) : [];
            if (legacyEstimate) for (let i = 1; i < track.length; i++) if (track[i][2] - track[i - 1][2] > 30000 && !breaks.includes(i)) breaks.push(i);
            for (let i = 1; i < track.length; i++) if (!breaks.includes(i)) { const elapsed = Math.max(1, (track[i][2] - track[i - 1][2]) / 1000); if (elapsed > 30 || _hav(track[i - 1], track[i]) / elapsed > 20) breaks.push(i); }
            const estimateSource = legacyEstimate ? b.track : b.estimatedTrack;
            const estimatedTrack = Array.isArray(estimateSource) ? estimateSource.slice(0, 5000).filter((p) => Array.isArray(p) && Number.isFinite(Number(p[0])) && Number.isFinite(Number(p[1])) && Math.abs(Number(p[0])) <= 90 && Math.abs(Number(p[1])) <= 180).map((p) => [Number(p[0]), Number(p[1])]) : [];
            if (b.pauses != null && (!Array.isArray(b.pauses) || b.pauses.length > 200)) return TXT("bad pauses", 400);
            const pauses = (b.pauses || []).map((p) => ({ start: Number(p?.start), end: Number(p?.end), type: p?.type }));
            const tripStart = Number(b.start), tripEnd = Number(b.end);
            if (pauses.length && (!Number.isFinite(tripStart) || !Number.isFinite(tripEnd) || tripEnd <= tripStart)) return TXT("bad pauses", 400);
            if (pauses.some((p, i) => !Number.isFinite(p.start) || !Number.isFinite(p.end) || p.start < tripStart || p.end > tripEnd || p.end <= p.start || !["manual", "auto"].includes(p.type) || (i > 0 && p.start < pauses[i - 1].end))) return TXT("bad pauses", 400);
            const restSec = Math.round(pauses.reduce((sum, p) => sum + (p.end - p.start), 0) / 1000);
            const distKm = Math.round(_trackKm(track, breaks) * 100) / 100;
            const clientId = String(b.clientId || "").replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 64);
            const id = String(b.id) + "_" + (clientId || Date.now());
            const previous = clientId ? await KV.get("trip:" + id) : null;
            if (previous) {
              const old = JSON.parse(previous);
              if (String(old.uid) !== String(b.id)) return TXT("forbidden", 403);
              return J(JSON.stringify({ ok: true, id, distKm: old.distKm, duplicate: true }));
            }
            const trip = {
              id, uid: String(b.id), nick: String(b.nick || "").slice(0, 20),
              title: String(b.title || "카누잉").slice(0, 40),
              start: Number(b.start) || 0, end: Number(b.end) || 0, durSec: Number(b.durSec) || 0, restSec, pauses,
              distKm, track, breaks, launch: b.launch || null, landing: b.landing || null,
              gpsTrack: track, estimatedTrack, estimatedKm: Math.round(_trackKm(estimatedTrack, []) * 100) / 100,
              recordVersion: 2,
              estimated: !!b.estimated, courseId: String(b.courseId || "").slice(0, 30),
              courseName: String(b.courseName || "").slice(0, 80), courseProgress: Math.max(0, Math.min(100, Number(b.courseProgress) || 0)),
              shared: !!b.shared, ct: Date.now(), clientId: clientId,
            };
            await KV.put("trip:" + id, JSON.stringify(trip));
            const sum = { id, title: trip.title, start: trip.start, end: trip.end, distKm, durSec: trip.durSec, restSec, shared: trip.shared, recordVersion: 2,
              estimated: trip.estimated, courseName: trip.courseName, courseProgress: trip.courseProgress };
            let ut = []; try { ut = JSON.parse((await KV.get("utrips:" + trip.uid)) || "[]"); } catch (e) {}
            ut.unshift(sum); if (ut.length > 500) ut = ut.slice(0, 500);
            await KV.put("utrips:" + trip.uid, JSON.stringify(ut));
            let bd = {}; try { bd = JSON.parse((await KV.get("board_measured_v2")) || "{}"); } catch (e) {}
            const en = bd[trip.uid] || { nick: trip.nick, totalKm: 0, trips: 0 };
            en.nick = trip.nick || en.nick; en.totalKm = Math.round((en.totalKm + distKm) * 100) / 100; en.trips++;
            bd[trip.uid] = en; await KV.put("board_measured_v2", JSON.stringify(bd));
            if (trip.shared) {
              let feed = []; try { feed = JSON.parse((await KV.get("feed")) || "[]"); } catch (e) {}
              feed.unshift({ id, uid: trip.uid, nick: trip.nick, title: trip.title, distKm, durSec: trip.durSec, restSec, start: trip.start,
                estimated: trip.estimated, recordVersion: 2, courseName: trip.courseName, courseProgress: trip.courseProgress });
              if (feed.length > 500) feed = feed.slice(0, 500);
              await KV.put("feed", JSON.stringify(feed));
            }
            return J(JSON.stringify({ ok: true, id, distKm }));
          }
          if (action === "share") {
            const id = String(b.tripId || "");
            const t = await KV.get("trip:" + id); if (!t) return TXT("bad", 400);
            const trip = JSON.parse(t);
            if (String(trip.uid) !== String(b.id)) return TXT("forbidden", 403);
            trip.shared = !!b.shared; await KV.put("trip:" + id, JSON.stringify(trip));
            let ut = []; try { ut = JSON.parse((await KV.get("utrips:" + trip.uid)) || "[]"); } catch (e) {}
            ut = ut.map((x) => (x.id === id ? { ...x, shared: trip.shared } : x));
            await KV.put("utrips:" + trip.uid, JSON.stringify(ut));
            let feed = []; try { feed = JSON.parse((await KV.get("feed")) || "[]"); } catch (e) {}
            feed = feed.filter((x) => x.id !== id);
            if (trip.shared) feed.unshift({ id, uid: trip.uid, nick: trip.nick, title: trip.title, distKm: trip.distKm,
              durSec: trip.durSec, restSec: trip.restSec || 0, start: trip.start, estimated: trip.estimated, recordVersion: trip.recordVersion || 1,
              courseName: trip.courseName, courseProgress: trip.courseProgress });
            if (feed.length > 500) feed = feed.slice(0, 500);
            await KV.put("feed", JSON.stringify(feed));
            return J(JSON.stringify({ ok: true, shared: trip.shared }));
          }
          if (action === "delete") {
            const id = String(b.tripId || "");
            const t = await KV.get("trip:" + id); if (!t) return TXT("bad", 400);
            const trip = JSON.parse(t);
            const isOwner = String(trip.uid) === String(b.id), isAdmin = !!env.ADMIN_KEY && String(b.adminKey) === String(env.ADMIN_KEY);
            if (!isOwner && !isAdmin) return TXT("forbidden", 403);
            await KV.delete("trip:" + id);
            let ut = []; try { ut = JSON.parse((await KV.get("utrips:" + trip.uid)) || "[]"); } catch (e) {}
            await KV.put("utrips:" + trip.uid, JSON.stringify(ut.filter((x) => x.id !== id)));
            let feed = []; try { feed = JSON.parse((await KV.get("feed")) || "[]"); } catch (e) {}
            await KV.put("feed", JSON.stringify(feed.filter((x) => x.id !== id)));
            let bd = {}; try { bd = JSON.parse((await KV.get("board_measured_v2")) || "{}"); } catch (e) {}
            if (trip.recordVersion === 2 && bd[trip.uid]) {
              bd[trip.uid].totalKm = Math.max(0, Math.round((bd[trip.uid].totalKm - trip.distKm) * 100) / 100);
              bd[trip.uid].trips = Math.max(0, bd[trip.uid].trips - 1);
              await KV.put("board_measured_v2", JSON.stringify(bd));
            }
            return J(JSON.stringify({ ok: true }));
          }
          return TXT("action", 400);
        }
        return TXT("method", 405);
      }
    }

    // 0-10) 소양호 카누잉 종주 참가 확인 — 로그인 사용자만 제출, KV "soyang_traverse_signups"
    if (url.pathname.endsWith("/soyang-travers")) {
      const origin = req.headers.get("Origin") || "*";
      const cors = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
      };
      if (req.method === "OPTIONS") return new Response(null, { headers: cors });
      if (req.method !== "POST") return new Response("method", { status: 405, headers: cors });
      const KV = env.PLACES;
      if (!KV) return new Response("no-store", { status: 500, headers: cors });
      let b = {}; try { b = await req.json(); } catch (e) {}
      const uid = String(b.id || "").slice(0, 40);
      if (!uid || !(await _tokOk(env, uid, b.tok))) return new Response("relogin", { status: 401, headers: cors });
      const name = String(b.name || "").trim().slice(0, 40);
      const userName = String(b.userName || b.cafeNick || "").trim().slice(0, 40);
      const phone = String(b.phone || "").trim().slice(0, 30);
      const agreed = !!b.agreed;
      const privacyAgreed = !!b.privacyAgreed;
      if (!agreed || !privacyAgreed || !name || !userName || !phone) return new Response("bad", { status: 400, headers: cors });
      let arr = []; try { arr = JSON.parse((await KV.get("soyang_traverse_signups")) || "[]"); } catch (e) {}
      const rec = {
        uid,
        kakaoNick: String(b.nick || "").slice(0, 40),
        name,
        userName,
        phone,
        agreed,
        privacyAgreed,
        ua: String(req.headers.get("User-Agent") || "").slice(0, 160),
        t: Date.now(),
      };
      arr = arr.filter((x) => String(x.uid || "") !== uid);
      arr.unshift(rec);
      if (arr.length > 500) arr = arr.slice(0, 500);
      await KV.put("soyang_traverse_signups", JSON.stringify(arr));
      if (env.LOG_WEBHOOK) ctx.waitUntil(fetch(env.LOG_WEBHOOK, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          type: "suggest",
          cat: "소양호종주",
          place: "soyang-travers",
          nick: rec.kakaoNick,
          text: "카카오ID: " + uid + " / 실명: " + name + " / 카누맵 사용자명: " + userName + " / 휴대전화: " + phone + " / 안전동의: Y / 개인정보동의: Y",
          lat: "",
          lng: "",
          img: "",
        }),
      }).catch(() => {}));
      return new Response(JSON.stringify({ ok: true }), { headers: { ...cors, "Content-Type": "application/json" } });
    }

    // 1) 로그인 시작
    if (!code) {
      const auth = "https://kauth.kakao.com/oauth/authorize?response_type=code"
        + "&client_id=" + env.KAKAO_REST_KEY
        + "&redirect_uri=" + encodeURIComponent(REDIRECT)
        + (back ? "&state=" + encodeURIComponent(back) : "");
      return Response.redirect(auth, 302);
    }

    // 2) code → access_token
    const form = new URLSearchParams({
      grant_type: "authorization_code",
      client_id: env.KAKAO_REST_KEY,
      redirect_uri: REDIRECT,
      code,
    });
    if (env.KAKAO_CLIENT_SECRET) form.set("client_secret", env.KAKAO_CLIENT_SECRET);
    const tokRes = await fetch("https://kauth.kakao.com/oauth/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded;charset=utf-8" },
      body: form,
    });
    const tok = await tokRes.json();
    if (!tok.access_token) {
      return new Response("login failed: " + JSON.stringify(tok), { status: 400 });
    }

    // 3) 사용자 정보
    const meRes = await fetch("https://kapi.kakao.com/v2/user/me", {
      headers: { Authorization: "Bearer " + tok.access_token },
    });
    const me = await meRes.json();
    const id = String(me.id || "");
    const kakaoNick =
      (me.kakao_account && me.kakao_account.profile && me.kakao_account.profile.nickname) ||
      (me.properties && me.properties.nickname) || "";
    let nick = kakaoNick;
    const member = id ? await _memberGet(env, id) : null;
    if (memberRecordIsActive(member)) {
      nick = member.nick;
      const ua = req.headers.get("User-Agent") || "";
      ctx.waitUntil(_recordMemberAccess(env, id, "login", /mobile|android|iphone|ipad|ipod/i.test(ua) ? "모바일" : "PC", member));
    } else if (env.PLACES && id) {
      // 기존 닉네임은 명시적 재동의를 받는 가입 화면의 제안값으로만 사용한다.
      try { const legacy = JSON.parse((await env.PLACES.get("profile:" + id)) || "null"); if (legacy && legacy.nick) nick = legacy.nick; } catch (e) {}
    }

    const site = env.SITE_URL || "https://canoe.crowdbase.kr/";
    const dest = back ? (/^https?:\/\//.test(back) ? back : site.replace(/\/$/, "") + back) : site;
    const idTok = await _tokFor(env, String(id));
    const backUrl = dest + "#login=" + encodeURIComponent(id) + "&nick=" + encodeURIComponent(nick) + "&tok=" + encodeURIComponent(idTok);
    return Response.redirect(backUrl, 302);
  },
};
