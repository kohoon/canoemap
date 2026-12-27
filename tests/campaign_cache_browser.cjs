const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { chromium } = require('/Users/kej1205/projects/canoemap/node_modules/playwright');

(async () => {
  const root = path.resolve(__dirname, '..');
  const oldWorker = execFileSync('git', ['show', '45158d1:service-worker.js'], { cwd: root, encoding: 'utf8' });
  const oldCampaign = execFileSync('git', ['show', 'fe5bfd1:assets/events/campaigns-2026.js'], { cwd: root, encoding: 'utf8' });
  const newWorker = fs.readFileSync(path.join(root, 'service-worker.js'), 'utf8');
  let upgraded = false;
  let workerUpgraded = false;
  const server = http.createServer((req, res) => {
    const pathname = new URL(req.url, 'http://test').pathname;
    if (pathname === '/' || pathname === '/index.html') {
      const script = upgraded ? 'winter-only-20261227.js' : 'campaigns-2026.js?v=20261224-cards';
      res.setHeader('Content-Type', 'text/html; charset=utf-8');
      return res.end('<meta charset="utf-8"><link rel="stylesheet" href="/assets/events/campaigns-2026.css"><script defer src="/assets/events/' + script + '"></script><script>navigator.serviceWorker.register("/service-worker.js")</script>');
    }
    if (pathname === '/service-worker.js') {
      res.setHeader('Content-Type', 'application/javascript; charset=utf-8');
      return res.end(workerUpgraded ? newWorker : oldWorker);
    }
    if (pathname === '/assets/events/campaigns-2026.js') {
      res.setHeader('Content-Type', 'application/javascript; charset=utf-8');
      return res.end(oldCampaign);
    }
    const file = path.resolve(root, '.' + pathname);
    if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) return res.writeHead(404).end();
    res.setHeader('Content-Type', pathname.endsWith('.js') ? 'application/javascript; charset=utf-8' : pathname.endsWith('.css') ? 'text/css' : 'image/jpeg');
    res.end(fs.readFileSync(file));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext();
    await context.route('https://unpkg.com/**', route => route.abort());
    await context.addInitScript(() => { Date.now = () => Date.parse('2026-12-27T06:00:00Z'); });
    const page = await context.newPage();
    await page.goto('http://127.0.0.1:' + server.address().port);
    await page.waitForFunction(() => navigator.serviceWorker.controller);
    await page.reload();
    await page.locator('.campaign-card.calendar').waitFor();
    assert.equal(await page.locator('.campaign-card').count(), 2);
    assert.ok(await page.evaluate(async () => (await caches.open('mycanoe-app-v27')).keys().then(keys => keys.some(k => k.url.includes('campaigns-2026.js')))));
    upgraded = true;
    await page.reload();
    await page.locator('.campaign-card.winter').waitFor();
    assert.equal(await page.locator('.campaign-card.calendar').count(), 0);
    assert.equal(await page.locator('.campaign-card').count(), 1);
    assert.ok(await page.evaluate(() => caches.has('mycanoe-app-v27')), 'first reload fixed even with old worker');
    workerUpgraded = true;
    await page.evaluate(async () => { const registration = await navigator.serviceWorker.getRegistration(); await registration.update(); });
    await page.waitForFunction(async () => await caches.has('mycanoe-app-v28') && !(await caches.has('mycanoe-app-v27')));
    await page.reload();
    await page.locator('.campaign-card.winter').waitFor();
    assert.equal(await page.locator('.campaign-card.calendar').count(), 0);
    const cachedCampaign = await page.evaluate(async () => (await caches.open('mycanoe-app-v28')).keys().then(keys => keys.some(k => k.url.includes('/assets/events/'))));
    assert.equal(cachedCampaign, false);
    console.log('PASS cached two-card popup → first reload winter-only with old worker → updated worker purges old app cache and bypasses event caching');
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
