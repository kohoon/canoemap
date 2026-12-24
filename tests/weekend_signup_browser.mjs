import assert from 'node:assert/strict';
import {createHmac} from 'node:crypto';
import {createRequire} from 'node:module';
import worker from '../workers/auth-worker.js';
const require=createRequire(import.meta.url);
const {chromium}=require('playwright');
const secret='weekend-browser-test',hash=x=>createHmac('sha256',secret).update(x).digest('hex');
const auth=id=>{const exp=Math.floor(Date.now()/1000)+3600;return `mc2.${exp}.${hash(`mc2|${id}|${exp}`).slice(0,32)}`;};
const browser=await chromium.launch({headless:true});
try{for(const mobile of [false,true]){
 const uid=mobile?'mobile-new':'desktop-new',data=new Map(),errors=[];
 const env={ADMIN_KEY:secret,SITE_URL:'https://canoe.crowdbase.kr/',PLACES:{get:async k=>data.get(k)??null,put:async(k,v)=>data.set(k,v),delete:async k=>data.delete(k)}};
 const context=await browser.newContext({viewport:mobile?{width:390,height:844}:{width:1440,height:1000},isMobile:mobile,hasTouch:mobile});
 await context.route(/googletagmanager\.com|google-analytics\.com/,route=>route.abort());
 await context.addInitScript(({uid,tok})=>localStorage.setItem('mc_user',JSON.stringify({uid,tok,nick:'가입테스트',kakaoNick:'가입테스트'})),{uid,tok:auth(uid)});
 await context.route('https://mycanoe-map.kohoon0140.workers.dev/**',async route=>{
  const req=route.request(),url=new URL(req.url());
  if(url.pathname==='/profile'&&req.method()!=='OPTIONS'){
   const res=await worker.fetch(new Request(req.url(),{method:req.method(),headers:{Origin:'https://canoe.crowdbase.kr','Content-Type':'application/json'},...(req.method()==='POST'?{body:req.postData()}:{} )}),env,{waitUntil(){}});
   await route.fulfill({status:res.status,headers:{'Access-Control-Allow-Origin':'*','Content-Type':'application/json'},body:await res.text()});
  }else await route.fulfill({status:200,headers:{'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'*','Access-Control-Allow-Methods':'GET,POST,OPTIONS','Content-Type':'application/json'},body:url.pathname==='/launch-sites'?'{"items":[],"truncated":false}':'[]'});
 });
 const p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));
 await p.goto(process.env.TEST_BASE_URL||'http://127.0.0.1:8770/',{waitUntil:'domcontentloaded'});
 await p.waitForSelector('#nickModal.open [data-w="province"]');
 assert.deepEqual(await p.locator('#signupWeekend [data-w=gear] input').evaluateAll(xs=>xs.map(x=>x.value)),['mycanoe','canoe','kayak','sup','other','none']);
 assert.equal(await p.locator('#nickModal .signup-privacy').evaluate(e=>e.open),false);
 await p.check('#termsAgree');await p.check('#privacyAgree');await p.click('#nickOk');
 assert.match(await p.locator('#nickMsg').innerText(),/시·도/);assert.equal([...data.keys()].some(k=>k.startsWith('member:')),false);
 await p.selectOption('#signupWeekend [data-w="province"]','경기도');await p.selectOption('#signupWeekend [data-w="city"]','성남시');
 await p.check('#signupWeekend [data-w="styles"] input[value="calm"]');await p.check('#signupWeekend [data-w="gear"] input[value="none"]');
 await p.locator('#signupWeekend').screenshot({path:'/tmp/weekend-signup-'+(mobile?'mobile':'desktop')+'.png'});
 await p.click('#nickOk');await p.waitForSelector('#nickModal.open',{state:'hidden'});
 const memberKey='member:'+hash('member-key|'+uid).slice(0,32);assert.equal(JSON.parse(data.get(memberKey)).weekendProfile.city,'성남시');
 await p.evaluate(()=>{document.getElementById('onboardingTour')?.classList.remove('open');openMyPage();});
 await p.click('#myWeekendEdit');await p.waitForSelector('.weekend-modal');
 assert.equal(await p.locator('.weekend-modal [data-w="city"]').inputValue(),'성남시');
 await p.selectOption('.weekend-modal [data-w="city"]','용인시');await p.click('.weekend-save');
 assert.match(await p.locator('.weekend-error').innerText(),/동의/);
 await p.check('.weekend-editor-consent input');await p.click('.weekend-save');await p.waitForSelector('.weekend-modal',{state:'hidden'});
 assert.equal(JSON.parse(data.get(memberKey)).weekendProfile.city,'용인시');
 await p.reload({waitUntil:'domcontentloaded'});await p.waitForFunction(()=>typeof _appProfile!=='undefined'&&_appProfile?.weekendProfile?.city==='용인시');
 assert.equal(await p.locator('#nickModal.open').count(),0);assert.deepEqual(errors,[]);
 console.log(JSON.stringify({mobile,signupRequired:true,saved:true,edit:true,reloaded:true,pageErrors:errors}));await context.close();
}}finally{await browser.close();}
