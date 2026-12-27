import {normalizeWeekendProfile} from '../assets/weekend/v2/schema.mjs';
const weekendProfile=normalizeWeekendProfile({province:'경기도',city:'성남시',styles:['calm'],gear:['none']});
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import worker from '../workers/auth-worker.js';
import { notifyNewMember } from '../workers/signup-notification.mjs';

const mails = [], properties = new Map();
const profileHeaders = ["닉네임","사는 지역","선호 카누잉 스타일","보유 보트 종류","수상레저 경력(카누 포함)","안내받고 싶은 지역 범위","최초 입력 시각","최종 수정 시각","입력 구분","가명 회원번호","이벤트 ID"];
function privateProfileSheet() {
  const rows = [profileHeaders.slice()];
  return {
    getLastRow: () => rows.length,
    appendRow: row => rows.push([...row]),
    getRange: (row, column, height, width) => ({
      getValues: () => rows.slice(row - 1, row - 1 + height).map(values => values.slice(column - 1, column - 1 + width)),
      setValues: values => values.forEach((cells, index) => { rows[row - 1 + index].splice(column - 1, width, ...cells); }),
    }),
  };
}
const profileSheets = new Map([['카누잉 위켄드', privateProfileSheet()], ['카누잉 위켄드 이력', privateProfileSheet()]]);
let quota = 20, mailFails = false, locks = 0;
const sandbox = {
  SpreadsheetApp: { getActiveSpreadsheet: () => ({ getId: () => "1HtVAoZ0Yhs-3F3ePQofpVgIi7B34c5yKr5uHUOahMcY", getSheetByName: name => profileSheets.get(name) }) },
  MailApp: { getRemainingDailyQuota: () => quota, sendEmail: m => {
    if (mailFails) throw Error('mail unavailable');
    mails.push(m);
  } },
  LockService: { getScriptLock: () => ({waitLock: () => { locks++; }, releaseLock: () => { locks--; }}) },
  PropertiesService: { getScriptProperties: () => ({getProperty: k => properties.get(k), setProperty: (k,v) => properties.set(k,v)}) },
  Utilities: { formatDate: (date, zone) => { assert.equal(zone,'Asia/Seoul'); return new Date(date.getTime()+9*3600000).toISOString().replace('T',' ').slice(0,19); } },
  ContentService: { createTextOutput: x => x }, console, Date,
};
vm.createContext(sandbox);
vm.runInContext(readFileSync(new URL('../integrations/google/apps_script.gs',import.meta.url),'utf8'),sandbox);
const webhook = body => sandbox.doPost({postData:{contents:JSON.stringify(body)}});
const event = {type:'signup',notify:true,memberId:'0123456789abcdef',nick:'물길친구',joinedAt:Date.parse('2026-11-30T01:02:03Z')};
assert.equal(webhook(event),'ok');
assert.equal(mails.length,1);
assert.equal(mails[0].to,'crowd@kakao.com');
assert.match(mails[0].subject,/신규 가입.*물길친구/);
assert.match(mails[0].body,/2026-11-30 10:02:03/);
assert.match(mails[0].body,/https:\/\/canoe.crowdbase.kr\/admin\//);
assert.ok(!mails[0].body.includes(event.memberId));
assert.equal(webhook(event),'ok');
assert.equal(mails.length,1,'webhook retry must not send twice');
assert.equal(webhook({...event,memberId:'bad'}).startsWith('err:'),true);
assert.equal(webhook({...event,notify:false}),'ok');
quota=0;
const retry={...event,memberId:'fedcba9876543210',nick:'<새 회원>'};
assert.match(webhook(retry),/^err:/);
assert.ok(!properties.has('signup_mail_'+retry.memberId));
quota=20;mailFails=true;
assert.match(webhook(retry),/^err:/);
assert.equal(locks,0,'lock must be released after mail failure');
mailFails=false;
assert.equal(webhook(retry),'ok');
assert.match(mails.at(-1).htmlBody,/&lt;새 회원&gt;/);
assert.equal(locks,0);

const secret='signup-test-secret';
const hmac=x=>createHmac('sha256',secret).update(x).digest('hex');
const tok=id=>{const exp=Math.floor(Date.now()/1000)+3600;return `mc2.${exp}.${hmac(`mc2|${id}|${exp}`).slice(0,32)}`;};
const data=new Map(), events=[], pending=[];
const env={ADMIN_KEY:secret,SITE_URL:'https://canoe.crowdbase.kr/',LOG_WEBHOOK:'https://webhook.example.test/',PLACES:{
 get:async k=>data.get(k)??null,put:async(k,v)=>data.set(k,v),delete:async k=>data.delete(k),
}};
const originalFetch=globalThis.fetch;
try {
 globalThis.fetch=async(url,init)=>{
   assert.equal(url,env.LOG_WEBHOOK);
   const body=JSON.parse(init.body);events.push(body);
   return new Response(body.type==='signup'?webhook(body):'ok');
 };
 const request=(id,nick,extra={})=>new Request('https://worker.example.test/profile',{method:'POST',headers:{Origin:'https://canoe.crowdbase.kr','Content-Type':'application/json'},body:JSON.stringify({id,tok:tok(id),nick,termsAgreed:true,privacyAgreed:true,weekendProfile,...extra})});
 const run=async(req,activeEnv=env)=>{const r=await worker.fetch(req,activeEnv,{waitUntil:p=>pending.push(p)});await Promise.all(pending.splice(0));return r;};
 const initial=mails.length;
 assert.equal((await run(request('new-member','새물길회원'))).status,200);
 assert.equal(mails.length,initial+1);
 const sent=events.find(e=>e.type==='signup');
 assert.equal(sent.nick,'새물길회원');assert.equal(sent.notify,true);assert.match(sent.memberId,/^[a-f0-9]{16}$/);
 assert.ok(!JSON.stringify(sent).includes('new-member'),'raw Kakao uid must not enter notification');
 assert.equal((await run(request('new-member','새물길회원'))).status,200);
 assert.equal((await run(new Request('https://worker.example.test/profile?uid=new-member&tok='+tok('new-member')))).status,200);
 assert.equal((await run(request('new-member','새물길이름',{action:'change-nick'}))).status,200);
 assert.equal((await run(request('missing-consent','미동의회원',{privacyAgreed:false}))).status,400);
 assert.equal((await run(request('duplicate-nick','새물길이름'))).status,409);
 assert.equal((await run(request('new-member','새물길이름',{action:'withdraw'}))).status,200);
 assert.equal((await run(request('new-member','재가입회원'))).status,403);
 assert.equal(mails.length,initial+1,'login/profile reads, renames, withdrawal, failed signup must not notify');
 assert.equal((await run(request('no-webhook','다른회원'),{...env,LOG_WEBHOOK:undefined})).status,200);
 let attempts=0;
 globalThis.fetch=async()=>{attempts++;if(attempts===1)return new Response('err: transient');return new Response('ok');};
 assert.equal(await notifyNewMember(env,{memberId:'a'.repeat(16),nick:'재시도',joinedAt:Date.now()}),true);
 assert.equal(attempts,2);
 globalThis.fetch=async()=>{throw Error('network down');};
 const originalError=console.error;console.error=()=>{};
 try {assert.equal(await notifyNewMember(env,event),false);}finally{console.error=originalError;}
} finally {globalThis.fetch=originalFetch;}
console.log('Signup mail: correct nickname/recipient/KST, no duplicates, only successful new registrations, retry and failure isolation: ok');
