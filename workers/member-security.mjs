import {weekendProfileIsComplete} from '../assets/weekend/v2/schema.mjs';
export const SESSION_TTL_SECONDS = 30 * 24 * 60 * 60;
export const TERMS_VERSION = "2026-09-16";
export const PRIVACY_VERSION = "2026-12-24";
export const ONBOARDING_VERSION = 1;
export const NICK_CHANGE_INTERVAL_MS = 14 * 24 * 60 * 60 * 1000;
const LEGEND_PREF_KEYS = [
  "protect", "wlz", "waterplay", "courses", "famous", "canoe", "obstacles",
  "roadview", "waterLevel", "damLevel", "cctv", "daiso", "hanaro",
  "courseExpedition", "courseBunbury", "courseMine", "courseOther",
];

export function normalizeLegendPrefs(value) {
  const source = value && typeof value === "object" && !Array.isArray(value) ? value : {};
  const out = {};
  for (const key of LEGEND_PREF_KEYS) if (typeof source[key] === "boolean") out[key] = source[key];
  return out;
}

export function normalizeCourseHiddenIds(value) {
  return Array.isArray(value) ? [...new Set(value.map(String).filter((id) => /^\d{13}$/.test(id)))].slice(0, 300) : [];
}

export function sessionExpiryIsValid(exp, nowSec) {
  exp = Number(exp); nowSec = Number(nowSec);
  return Number.isInteger(exp) && Number.isInteger(nowSec)
    && exp > nowSec && exp <= nowSec + SESSION_TTL_SECONDS + 300;
}

// A stored identifier alone never proves current membership.
export function memberRecordIsActive(member) {
  return !!member && member.status === "active";
}

export function memberProfile(member) {
  if (!memberRecordIsActive(member)) return null;
  // 이 필드가 없는 기존 회원은 신규 튜토리얼 대상이 아니다.
  const onboardingVersion = member.onboardingVersion == null
    ? ONBOARDING_VERSION : Math.max(0, Number(member.onboardingVersion) || 0);
  return {
    memberId: String(member.memberId || ""),
    nick: String(member.nick || ""),
    nickChangedAt: Number(member.nickChangedAt) || 0,
    nickChangeAvailableAt: member.nickChangedAt ? Number(member.nickChangedAt) + NICK_CHANGE_INTERVAL_MS : 0,
    t: Number(member.joinedAt) || 0,
    mypageTourSeen: Number(member.mypageTourSeen) || 0,
    channelWelcomeVersion: Math.max(0, Number(member.channelWelcomeVersion) || 0),
    onboardingVersion,
    onboardingStatus: String(member.onboardingStatus || ""),
    legendPrefs: normalizeLegendPrefs(member.legendPrefs),
    courseHiddenIds: normalizeCourseHiddenIds(member.courseHiddenIds),
    weekendProfile: member.weekendProfile || null,
    weekendProfileComplete: weekendProfileIsComplete(member.weekendProfile),
    weekendConsentAt: Number(member.weekendConsentAt) || 0,
    consentAt: Number(member.consentAt) || 0,
    termsVersion: String(member.termsVersion || ""),
    privacyVersion: String(member.privacyVersion || ""),
  };
}

export function publicMemberSummary(member) {
  return {
    memberId: String(member.memberId || ""),
    nick: String(member.nick || ""),
    status: member.status === "active" ? "active" : "withdrawn",
    joinedAt: Number(member.joinedAt) || 0,
    lastAt: Number(member.lastAt) || 0,
    lastLoginAt: Number(member.lastLoginAt) || 0,
    lastVisitAt: Number(member.lastVisitAt) || 0,
    lastAccessType: ["login", "visit", "paddling_visit"].includes(member.lastAccessType)
      ? member.lastAccessType : (Number(member.lastLoginAt) > 0 && Number(member.lastLoginAt) >= Number(member.lastVisitAt)
        ? "login" : (Number(member.lastVisitAt) > 0 ? "visit" : "unknown")),
    loginCount: Math.max(0, Number(member.loginCount) || 0),
    visitCount: Math.max(0, Number(member.visitCount) || 0),
    device: member.lastDevice === "mobile" ? "mobile" : "pc",
  };
}
