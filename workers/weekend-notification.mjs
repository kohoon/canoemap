import {weekendSummary,weekendProfileIsComplete} from '../assets/weekend/v2/schema.mjs';
export async function weekendNotification(member,kind){
 if(!weekendProfileIsComplete(member.weekendProfile))return null;
 const summary=weekendSummary(member.weekendProfile);
 const signature=JSON.stringify([member.memberId,Number(member.weekendRevision)||1,summary]);
 const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(signature));
 const eventId=[...new Uint8Array(bytes)].map(x=>x.toString(16).padStart(2,'0')).join('');
 return {type:'weekend_profile',notify:true,eventId,memberId:member.memberId,nick:member.nick,submittedAt:member.weekendUpdatedAt||Date.now(),changeKind:kind==='update'?'update':'completion',weekendSummary:summary};
}
export async function notifyWeekendProfile(env,member,kind){
 if(!env.LOG_WEBHOOK)return false;
 const event=await weekendNotification(member,kind);if(!event)return false;
 for(let attempt=0;attempt<2;attempt++){
  try{const r=await fetch(env.LOG_WEBHOOK,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(event),signal:AbortSignal.timeout(10000)});if(r.ok&&(await r.text()).trim()==='ok')return true;}catch{}
 }
 console.error('Weekend profile email notification delivery failed');return false;
}
