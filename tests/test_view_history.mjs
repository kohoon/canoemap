import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import worker from '../workers/auth-worker.js';
import { accessDay } from '../workers/access-history.mjs';

const secret='views-test-only', uid='123456789';
const hmac=v=>createHmac('sha256',secret).update(v).digest('hex');
const memberKey='member:'+hmac('member-key|'+uid).slice(0,32);
const member={memberId:'test-member',nick:'테스트회원',status:'active'};
let memberReads=0;
const store=new Map([[memberKey,JSON.stringify(member)]]),expires=new Map();
const env={ADMIN_KEY:secret,SITE_URL:'https://canoe.crowdbase.kr/',PLACES:{
  get:async k=>{if(k.startsWith('member:'))memberReads++;return store.get(k)||null;},
  put:async(k,v,opts)=>{store.set(k,v);expires.set(k,opts?.expiration);},
  list:async({prefix,cursor,limit=1000})=>{const all=[...store.keys()].filter(k=>k.startsWith(prefix)).sort();const start=Number(cursor)||0;return {keys:all.slice(start,start+limit).map(name=>({name})),list_complete:start+limit>=all.length,cursor:String(start+limit)};},
}};
const ctx={waitUntil(){}};
const request=(path,body,origin='https://canoe.crowdbase.kr')=>worker.fetch(new Request('https://worker.example'+path,{method:'POST',headers:{Origin:origin,'Content-Type':'application/json'},body:JSON.stringify(body)}),env,ctx);
const exp=Math.floor(Date.now()/1000)+3600;
const tok=`mc2.${exp}.${hmac(`mc2|${uid}|${exp}`).slice(0,32)}`;
const event={type:'course',targetId:'k1792928342277',name:'소양호',visitorId:'test-browser-00001',id:uid,tok,device:'mobile'};
assert.equal((await request('/view-event',event,'https://evil.example')).status,403);
assert.equal((await request('/view-event',{...event,tok:'bad'})).status,401);
assert.equal((await request('/view-event',{...event,type:'gps'})).status,400);
assert.equal((await request('/view-event',event)).status,200);
assert.equal((await request('/view-event',event)).status,200);
const eventKeys=()=>[...store.keys()].filter(k=>k.startsWith('view-event:'));
assert.equal(eventKeys().length,1,'retry must use the same event bucket');
const stored=store.get(eventKeys()[0]);
assert.ok(!stored.includes(uid)&&!stored.includes(tok)&&!stored.includes('테스트회원'));
assert.ok(expires.get(eventKeys()[0])>Date.now()/1000+29*86400);
const day=accessDay(Date.now());
assert.equal((await request('/admin-views',{key:'bad',day})).status,403);
assert.equal((await request('/admin-views',{key:secret,day:'2026-02-30'})).status,400);
let response=await request('/admin-views',{key:secret,day});
assert.equal(response.headers.get('Cache-Control'),'private, no-store');
let data=await response.json();
assert.equal(data.items[0].nick,'테스트회원');
assert.equal(data.items[0].memberId,'test-member');
assert.equal(data.items[0].device,'mobile');
const anon={type:'place',targetId:'139',name:'종민동',visitorId:'test-anonymous-0001',lat:36.989,lng:127.996};
assert.equal((await request('/view-event',anon)).status,200);
data=await (await request('/admin-views',{key:secret,day})).json();
assert.equal(data.items.length,2);
assert.ok(data.items.find(r=>r.type==='place').visitorId.startsWith('a:'));
assert.ok(!JSON.stringify(data).includes(anon.visitorId));
assert.equal((await request('/view-event',{...anon,lat:999})).status,400);
// Query a large day: paginate bounded KV reads rather than scanning every event.
for(let n=0;n<105;n++)store.set(`view-event:${day}:0000000000:${n.toString().padStart(3,'0')}`,JSON.stringify({at:n,type:'course',targetId:'1',visitorId:'a:fixture',name:'코스'}));
data=await (await request('/admin-views',{key:secret,day})).json();
assert.equal(data.items.length,20);assert.ok(data.cursor);
memberReads=0;const summary=await (await request('/admin-views',{key:secret,day,summary:true})).json();assert.equal(summary.items.length,40);assert.equal(memberReads,0);assert.ok(!JSON.stringify(summary).includes('memberKey'));assert.ok(!JSON.stringify(summary).includes('nick'));
let seen=data.items.length;while(data.cursor){data=await (await request('/admin-views',{key:secret,day,cursor:data.cursor})).json();assert.ok(data.items.length<=20);seen+=data.items.length;}
assert.equal(seen,107);
store.set(memberKey,JSON.stringify({...member,status:'withdrawn',nick:''}));
const originalPage=await (await request('/admin-views',{key:secret,day,cursor:'100'})).json();
assert.equal(originalPage.items.find(r=>r.memberId==='test-member').nick,'');
console.log('view history: origin/auth, anonymous identity, dedup, retention, privacy and pagination passed');
