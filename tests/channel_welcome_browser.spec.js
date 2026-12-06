const {test,expect,chromium}=require('@playwright/test');
const fs=require('fs'),http=require('http'),path=require('path');
const root=path.resolve(__dirname,'..');let server,base,browser;
test.beforeAll(async()=>{
 server=http.createServer((req,res)=>{let file=path.resolve(root,'.'+new URL(req.url,'http://localhost').pathname);if(fs.existsSync(file)&&fs.statSync(file).isDirectory())file=path.join(file,'index.html');if(!file.startsWith(root+'/')||!fs.existsSync(file))return res.writeHead(404).end();res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':file.endsWith('.svg')?'image/svg+xml':'text/html; charset=utf-8');fs.createReadStream(file).pipe(res);});
 await new Promise(r=>server.listen(0,'127.0.0.1',r));base='http://127.0.0.1:'+server.address().port;
 browser=await chromium.launch({headless:true,...(process.platform==='darwin'?{executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'}:{})});
});
test.afterAll(async()=>{await browser?.close();await new Promise(r=>server.close(r));});
function backend(){return {seen:new Set(),calls:0,profiles:0};}
async function session(db,uid,width=390,height=844,options={}){
 const context=await browser.newContext({viewport:{width,height},serviceWorkers:'block'});
 if(uid)await context.addInitScript(({uid})=>localStorage.setItem('mc_user',JSON.stringify({uid,nick:'기존회원',tok:'browser-test-token'})),{uid});
 if(options.block)await context.addInitScript(()=>document.addEventListener('DOMContentLoaded',()=>document.getElementById('rvModal')?.classList.add('open')));
 await context.route('https://mycanoe-map.kohoon0140.workers.dev/**',async route=>{
  const url=new URL(route.request().url());
  if(url.pathname==='/profile') {db.profiles++;return route.fulfill({json:{ok:true,profile:{memberId:uid,nick:'기존회원',onboardingVersion:1,channelWelcomeVersion:options.newMember?1:0}}});}
  if(url.pathname==='/channel-welcome'){
   db.calls++;
   if(options.fail)return route.fulfill({status:503,json:{ok:false}});
   const id=route.request().postDataJSON().id;const show=!db.seen.has(id);db.seen.add(id);
   return route.fulfill({json:{ok:true,show,version:1}});
  }
  if(url.pathname==='/recent-additions')return route.fulfill({json:{courses:[],places:[]}});
  if(url.pathname==='/log')return route.fulfill({json:{ok:true}});
  return route.fulfill({json:[]});
 });
 const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));await page.goto(base+'/',{waitUntil:'domcontentloaded'});
 return {context,page,errors};
}
for(const [width,height] of [[1280,800],[390,844],[320,568]]){
 test('once per account across reload and fresh device '+width,async()=>{
  test.setTimeout(60000);const db=backend();const first=await session(db,'account-a',width,height);const page=first.page;
  await expect(page.getByRole('dialog',{name:'카누맵 소식을 카카오톡으로 받아보세요'})).toBeVisible();
  await expect(page.locator('.cmw-topics')).toContainText('업데이트 소식');await expect(page.locator('.cmw-topics')).toContainText('투어 공지');await expect(page.locator('.cmw-topics')).toContainText('기타 이용 안내');
  await expect(page.locator('.cmw-add')).toHaveAttribute('href','https://pf.kakao.com/_UjExmX/friend');
  expect(await page.locator('.cmw-shell').evaluate(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight;})).toBe(true);
  expect(await page.locator('.cmw-close').evaluate(e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight&&r.height>=44;})).toBe(true);
  await page.locator('.cmw-later').focus();await page.keyboard.press('Tab');await expect(page.locator('.cmw-close')).toBeFocused();
  await page.keyboard.press('Shift+Tab');await expect(page.locator('.cmw-later')).toBeFocused();
  await page.screenshot({path:path.join(root,'test-results/channel-welcome-'+width+'.png')});
  await page.locator('.cmw-later').click();await expect(page.locator('.cmw-overlay')).toHaveCount(0);
  expect(await page.evaluate(()=>document.body.style.overflow)).not.toBe('hidden');
  await page.evaluate(()=>localStorage.clear());await page.reload({waitUntil:'domcontentloaded'});
  await expect.poll(()=>db.calls).toBe(2);await expect(page.locator('.cmw-overlay')).toHaveCount(0);
  await first.context.close();
  const device=await session(db,'account-a',width,height);await expect.poll(()=>db.calls).toBe(3);await expect(device.page.locator('.cmw-overlay')).toHaveCount(0);await device.context.close();
  const other=await session(db,'account-b',width,height);await expect(other.page.locator('.cmw-overlay')).toBeVisible();await other.page.locator('.cmw-close').click();await expect(other.page.locator('.cmw-overlay')).toHaveCount(0);
  expect(first.errors).toEqual([]);expect(other.errors).toEqual([]);await other.context.close();
 });
}
test('waits for other dialogs, Escape dismisses; new members and errors never show',async()=>{
 test.setTimeout(60000);const db=backend();const held=await session(db,'held-account',390,844,{block:true});
 await expect.poll(()=>held.page.evaluate(()=>CanoemapChannelWelcome.pending())).toBe(true);await held.page.waitForTimeout(800);expect(db.calls).toBe(0);
 await held.page.evaluate(()=>document.getElementById('rvModal').classList.remove('open'));await expect(held.page.locator('.cmw-overlay')).toBeVisible();await held.page.keyboard.press('Escape');await expect(held.page.locator('.cmw-overlay')).toHaveCount(0);await held.context.close();
 const fresh=await session(db,'new-account',390,844,{newMember:true});await expect.poll(()=>db.profiles).toBe(2);expect(await fresh.page.evaluate(()=>CanoemapChannelWelcome.pending())).toBe(false);expect(db.calls).toBe(1);await fresh.context.close();
 const failed=await session(db,'failed-account',390,844,{fail:true});await expect.poll(()=>db.calls).toBe(2);await expect.poll(()=>failed.page.evaluate(()=>CanoemapChannelWelcome.pending())).toBe(false);await expect(failed.page.locator('.cmw-overlay')).toHaveCount(0);expect(failed.errors).toEqual([]);await failed.context.close();
 const anon=await session(db,null);await expect.poll(()=>anon.page.evaluate(()=>typeof CanoemapChannelWelcome)).toBe('object');expect(await anon.page.evaluate(()=>CanoemapChannelWelcome.pending())).toBe(false);await expect(anon.page.locator('.cmw-overlay')).toHaveCount(0);expect(db.calls).toBe(2);await anon.context.close();
});
