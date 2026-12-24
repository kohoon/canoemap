import assert from 'node:assert/strict';import {createHmac} from 'node:crypto';import fs from 'node:fs';import vm from 'node:vm';
import worker from '../workers/auth-worker.js';import {weekendNotification} from '../workers/weekend-notification.mjs';
import {normalizeWeekendProfile} from '../assets/weekend/v2/schema.mjs';
const mails=[],props=new Map(),pending=[],events=[];let quota=50;
const sandbox={console,Date,SpreadsheetApp:{getActiveSpreadsheet:()=>({})},MailApp:{getRemainingDailyQuota:()=>quota,sendEmail:x=>mails.push(x)},LockService:{getScriptLock:()=>({waitLock(){},releaseLock(){}})},PropertiesService:{getScriptProperties:()=>({getProperty:k=>props.get(k),setProperty:(k,v)=>props.set(k,v)})},ContentService:{createTextOutput:x=>x},Utilities:{formatDate:(date,tz)=>{assert.equal(tz,'Asia/Seoul');return new Date(+date+9*3600000).toISOString().replace('T',' ').slice(0,19);}}};
vm.createContext(sandbox);vm.runInContext(fs.readFileSync(new URL('../integrations/google/apps_script.gs',import.meta.url),'utf8'),sandbox);
const secret='weekend-notification-fixture',h=x=>createHmac('sha256',secret).update(x).digest('hex'),key=id=>'member:'+h('member-key|'+id).slice(0,32),tok=id=>{const exp=Math.floor(Date.now()/1000)+3600;return `mc2.${exp}.${h(`mc2|${id}|${exp}`).slice(0,32)}`;};
const data=new Map(),env={ADMIN_KEY:secret,SITE_URL:'https://canoe.crowdbase.kr/',LOG_WEBHOOK:'https://weekend-mail.example.test/',PLACES:{get:async k=>data.get(k)??null,put:async(k,v)=>data.set(k,v),delete:async k=>data.delete(k)}};
const profile=normalizeWeekendProfile({province:'경기도',city:'성남시',styles:['calm','camping'],gear:['mycanoe'],experience:'from2to5',regionRange:'adjacent'});
const post=async(id,extra)=>{const r=await worker.fetch(new Request('https://worker.test/profile',{method:'POST',headers:{Origin:env.SITE_URL.slice(0,-1),'Content-Type':'application/json'},body:JSON.stringify({id,tok:tok(id),...extra})}),env,{waitUntil:p=>pending.push(p)});await Promise.all(pending.splice(0));return r;};
const receive=body=>sandbox.doPost({postData:{contents:JSON.stringify(body)}});
const original=globalThis.fetch;
try{
 globalThis.fetch=async(url,init)=>{assert.equal(url,env.LOG_WEBHOOK);const body=JSON.parse(init.body);events.push(body);return new Response(['signup','weekend_profile'].includes(body.type)?receive(body):'ok');};
 let r=await post('brand-new',{nick:'신규패들러',termsAgreed:true,privacyAgreed:true,weekendProfile:profile});assert.equal(r.status,200);assert.equal(mails.length,1);assert.equal(mails[0].to,'crowd@kakao.com');assert.match(mails[0].body,/마이카누/);assert.match(mails[0].body,/인접 광역시·도까지/);assert.match(mails[0].body,/2년 이상~5년 미만/);
 const old={status:'active',memberId:h('member-id|legacy').slice(0,16),nick:'기존패들러',joinedAt:1};data.set(key('legacy'),JSON.stringify(old));
 r=await post('legacy',{action:'weekend-profile',weekendPrivacyAgreed:true,weekendProfile:profile});assert.equal(r.status,200);assert.equal((await r.json()).profile.weekendProfileComplete,true);assert.equal(mails.length,2);assert.match(mails[1].subject,/추천 정보 입력/);
 const stored=JSON.parse(data.get(key('legacy')));assert.equal(stored.joinedAt,1);assert.equal(stored.nick,old.nick);assert.equal(stored.memberId,old.memberId);const firstEvent=events.find(x=>x.type==='weekend_profile');
 assert.ok(!JSON.stringify(firstEvent).includes('cw-signup')&&!JSON.stringify(firstEvent).includes('brand-new'));assert.equal('weekendProfile' in firstEvent,false);assert.equal(firstEvent.weekendSummary.boats[0],'마이카누');
 assert.equal(receive(firstEvent),'ok');assert.equal(mails.length,2,'same event retry must not duplicate');
 r=await post('legacy',{action:'weekend-profile',weekendPrivacyAgreed:true,weekendProfile:{...profile,styles:[...profile.styles].reverse()}});assert.equal(r.status,200);assert.equal((await r.json()).unchanged,true);assert.equal(mails.length,2,'same choices with different array order must not email');
 r=await post('legacy',{action:'weekend-profile',weekendPrivacyAgreed:true,weekendProfile:{...profile,city:'용인시'}});assert.equal(r.status,200);assert.equal(mails.length,3);assert.match(mails[2].subject,/추천 정보 수정/);assert.match(mails[2].body,/용인시/);
 r=await post('legacy',{action:'weekend-profile',weekendPrivacyAgreed:true,weekendProfile:{...profile,gear:[]}});assert.equal(r.status,400);assert.equal(mails.length,3);
 const eventA=await weekendNotification({...stored,weekendRevision:5},'update'),eventB=await weekendNotification({...stored,weekendRevision:6},'update');assert.notEqual(eventA.eventId,eventB.eventId);
 quota=0;const log=console.error;console.error=()=>{};try{r=await post('legacy',{action:'weekend-profile',weekendPrivacyAgreed:true,weekendProfile:{...profile,city:'수원시'}});}finally{console.error=log;}assert.equal(r.status,200,'mail failure must not roll back submitted info');assert.equal(JSON.parse(data.get(key('legacy'))).weekendProfile.city,'수원시');assert.equal(mails.length,3);
 const badEvent={...firstEvent,eventId:'a'.repeat(64),weekendSummary:{...firstEvent.weekendSummary,boats:['<script>bad</script>']}};quota=50;assert.equal(receive(badEvent),'ok');assert.ok(mails.at(-1).htmlBody.includes('&lt;script&gt;'));assert.ok(!mails.at(-1).htmlBody.includes('<script>'));
}finally{globalThis.fetch=original;}
console.log('Preference email: new signup and legacy completion/update summaries, only changed input, canonical choices, event dedupe, escaping and save isolation PASS');
