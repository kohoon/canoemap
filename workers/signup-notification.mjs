import {weekendSummary,weekendProfileIsComplete} from '../assets/weekend/v2/schema.mjs';
// Registration notifications are separate from ordinary login/access events.
export async function notifyNewMember(env, member) {
  if (!env.LOG_WEBHOOK) return false;
  const body = JSON.stringify({
    type: 'signup', notify: true,
    memberId: member.memberId, nick: member.nick, joinedAt: member.joinedAt,
    ...(weekendProfileIsComplete(member.weekendProfile)?{weekendSummary:weekendSummary(member.weekendProfile)}:{}),
  });
  // A retried webhook is deduplicated by memberId by the mail receiver.
  for (let attempt = 0; attempt < 2; attempt++) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(env.LOG_WEBHOOK, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body, signal: controller.signal,
      });
      if (response.ok && (await response.text()).trim() === 'ok') return true;
    } catch (_) {
      // Email delivery must never roll back a successfully saved registration.
    } finally { clearTimeout(timeout); }
  }
  console.error('New member email notification delivery failed');
  return false;
}
