import assert from 'node:assert/strict';
import {createHmac} from 'node:crypto';
import worker from '../workers/auth-worker.js';
import {ChannelWelcomeState} from '../workers/channel-welcome-state.mjs';
import {memberProfile} from '../workers/member-security.mjs';
const secret='channel-welcome-test-secret';
const hash=value=>createHmac('sha256',secret).update(value).digest('hex');
const key=uid=>'member:'+hash('member-key|'+uid).slice(0,32);
const token=(uid,expired=false)=>{const exp=Math.floor(Date.now()/1000)+(expired?-10:3600);return `mc2.${exp}.${hash(`mc2|${uid}|${exp}`).slice(0,32)}`;};
const records=new Map(), states=new Map();
function durableState(name){
  if(!states.has(name)){
    const values=new Map();let queue=Promise.resolve();
    states.set(name,{values,storage:{get:async k=>values.get(k),put:async(k,v)=>{values.set(k,v);}},blockConcurrencyWhile(fn){const result=queue.then(fn);queue=result.catch(()=>{});return result;}});
  }
  return states.get(name);
}
const namespace={idFromName:name=>name,get:name=>({fetch:request=>new ChannelWelcomeState(durableState(name)).fetch(request)})};
const env={ADMIN_KEY:secret,SITE_URL:'https://canoe.crowdbase.kr/',PLACES:{get:async k=>records.get(k)??null,put:async(k,v)=>{records.set(k,v);},delete:async k=>records.delete(k)},CHANNEL_WELCOME:namespace};
const active=uid=>({status:'active',memberId:hash('member-id|'+uid).slice(0,16),nick:'기존회원',legendPrefs:{hanaro:false},joinedAt:1});
for(const uid of ['alice','bob','new','withdrawn'])records.set(key(uid),JSON.stringify({...active(uid),...(uid==='new'?{channelWelcomeVersion:1}:{}),...(uid==='withdrawn'?{status:'withdrawn'}:{})}));
const ctx={waitUntil(){}};
const post=(uid,options={})=>worker.fetch(new Request('https://mycanoe-map.kohoon0140.workers.dev/channel-welcome',{
  method:'POST',headers:{Origin:options.origin??'https://canoe.crowdbase.kr','Content-Type':'application/json'},body:JSON.stringify({id:uid,tok:options.tok??token(uid),memberId:'untrusted-target'})
}),options.env??env,ctx);
assert.equal((await post('alice',{origin:'https://evil.example'})).status,403);
assert.equal((await post('alice',{tok:token('alice',true)})).status,401);
assert.equal((await post('alice',{tok:token('bob')})).status,401);
assert.equal((await post('withdrawn')).status,403);
assert.equal((await post('missing')).status,403);
const concurrent=await Promise.all([post('alice'),post('alice')]);
const results=await Promise.all(concurrent.map(r=>r.json()));
assert.equal(results.filter(r=>r.show).length,1,'simultaneous logins must grant one display');
assert.equal((await (await post('alice')).json()).show,false,'fresh request/device must not reset display');
assert.equal((await (await post('bob')).json()).show,true,'another account is independent');
assert.equal((await (await post('new')).json()).show,false,'new signup campaign exclusion');
assert.equal(memberProfile(active('alice')).channelWelcomeVersion,0);
assert.equal(memberProfile({...active('alice'),channelWelcomeVersion:1}).channelWelcomeVersion,1);
assert.equal(JSON.parse(records.get(key('alice'))).legendPrefs.hanaro,false,'claim must not rewrite member preferences');
assert.equal(concurrent[0].headers.get('Cache-Control'),'no-store');
assert.equal(states.size,2,'unauthorized, withdrawn and new accounts must not create claim storage');
assert.equal((await post('alice',{env:{...env,CHANNEL_WELCOME:undefined}})).status,503);
assert.equal((await post('alice',{env:{...env,CHANNEL_WELCOME:{idFromName:namespace.idFromName,get(){throw Error('store failure');}}}})).status,503);
// A new DO instance uses persistent storage, rather than an in-memory flag.
const state=durableState('restart-test');
assert.equal((await (await new ChannelWelcomeState(state).fetch(new Request('https://internal/claim',{method:'POST'}))).json()).show,true);
assert.equal((await (await new ChannelWelcomeState(state).fetch(new Request('https://internal/claim',{method:'POST'}))).json()).show,false);
const registration = await worker.fetch(new Request('https://mycanoe-map.kohoon0140.workers.dev/profile', {
 method:'POST',headers:{Origin:'https://canoe.crowdbase.kr','Content-Type':'application/json'},
 body:JSON.stringify({id:'brand-new',tok:token('brand-new'),nick:'신규안내회원',termsAgreed:true,privacyAgreed:true,weekendProfile:{province:'경기도',city:'성남시',styles:['calm'],gear:['none']}})
}),env,ctx);
assert.equal(registration.status,200);
assert.equal((await registration.json()).profile.channelWelcomeVersion,1);
assert.equal((await (await post('brand-new')).json()).show,false);
console.log('account-wide channel invitation: auth, concurrent claims, persistence, per-account isolation, signup exclusion and store failures passed');
