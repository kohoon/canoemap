import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {randomUUID} from 'node:crypto';
for(const file of ['index.html','map.html','test.html','tour/legacy.html']){
 const html=fs.readFileSync(file,'utf8');
 for(const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi))if(!/type=["'](?:application\/|module)/.test(match[1]))new vm.Script(match[2],{filename:file});
 assert.ok(html.includes("if(shareId)logDetailView('course',String(shareId),course.name)"));
 assert.ok(html.includes("if(pl.cat==='런칭/랜딩')logDetailView('place'"));
}
const source=fs.readFileSync('index.html','utf8');const code=source.slice(source.indexOf('// Detail views only;'),source.indexOf('let _profilePromise=null;'));
let user=null,admin=false,requests=[];const storage=new Map();
const context=vm.createContext({Map,Date,JSON,crypto:{randomUUID},adminKey:()=>admin,getUser:()=>user,devType:()=> '모바일',WORKER_URL:'https://worker.example/',localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},fetch:async(url,opts)=>{requests.push({url,body:JSON.parse(opts.body)});return {ok:true};}});
vm.runInContext(code,context);
vm.runInContext("logDetailView('course','123','테스트');logDetailView('course','123','테스트');",context);
assert.equal(requests.length,1);assert.ok(!requests[0].body.id);assert.equal(requests[0].body.device,'mobile');
user={uid:'12345678',tok:'test-token'};vm.runInContext("logDetailView('course','123','테스트')",context);assert.equal(requests.length,2);assert.equal(requests[1].body.id,user.uid);
admin=true;vm.runInContext("logDetailView('place','139','종민동',{lat:36,lng:127})",context);assert.equal(requests.length,2);
console.log('detail-view client: generated JS syntax, hooks, dedup, login transition and admin exclusion passed');
