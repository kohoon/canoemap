const { test, expect, chromium, webkit } = require('@playwright/test');
const fs = require('fs');
const http = require('http');
const path = require('path');

const root = path.resolve(__dirname, '..');
let server;
let baseURL;

test.beforeAll(async () => {
  server = http.createServer((request, response) => {
    const pathname = decodeURIComponent(new URL(request.url, 'http://localhost').pathname);
    const relative = pathname === '/' ? 'index.html' : (pathname.replace(/^\/+/, '') + (pathname.endsWith('/') ? 'index.html' : ''));
    const file = path.resolve(root, relative);
    if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      response.writeHead(404).end('not found');
      return;
    }
    const ext = path.extname(file);
    const types = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.mjs': 'application/javascript', '.webmanifest': 'application/manifest+json', '.svg': 'image/svg+xml', '.geojson': 'application/geo+json', '.png': 'image/png' };
    response.writeHead(200, { 'Content-Type': types[ext] || 'application/octet-stream' });
    fs.createReadStream(file).pipe(response);
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  baseURL = `http://127.0.0.1:${server.address().port}`;
});

test.afterAll(async () => {
  if (server) await new Promise((resolve) => server.close(resolve));
});

test('regional water tiles route a non-special river without Overpass', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  let overpassRequests = 0;
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => { overpassRequests++; return route.abort(); });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(() => waterRoute(
    { lat: 35.625742, lng: 127.2002622 }, { lat: 35.6260645, lng: 127.1749449 }));
  expect(result.err).toBeUndefined();
  expect(result.km).toBeGreaterThan(1);
  expect(result.km).toBeLessThan(10);
  expect(overpassRequests).toBe(0);
  await context.close();
  await browser.close();
});

test('Mokdo to Suju Palbong uses the nearby river instead of a distant shoreline', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const mobile of [false, true]) {
    const context = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 800 }, isMobile: mobile });
    await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => route.abort());
    const page = await context.newPage();
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    for (const start of [{ lat: 36.8753204, lng: 127.8567213 }, { lat: 36.8690236, lng: 127.8536208 }]) {
      const result = await page.evaluate((p) => waterRoute(p, { lat: 36.90643, lng: 127.93427 }), start);
      expect(result.err).toBeUndefined();
      expect(result.km).toBeGreaterThan(5);
      const accessMeters = await page.evaluate((access) => map.distance(access[0][0], access[0][1]), result.access);
      expect(accessMeters).toBeLessThan(500);
      const reverse = await page.evaluate((p) => waterRoute({ lat: 36.90643, lng: 127.93427 }, p), start);
      expect(reverse.err).toBeUndefined();
      const reverseAccessMeters = await page.evaluate((access) => map.distance(access[access.length - 1][0], access[access.length - 1][1]), reverse.access);
      expect(reverseAccessMeters).toBeLessThan(500);
    }
    await context.close();
  }
  await browser.close();
});

test('regional water tiles connect a long river across chunk and tile boundaries', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  let overpassRequests = 0;
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => { overpassRequests++; return route.abort(); });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(() => waterRoute(
    { lat: 35.5417443, lng: 127.1087936 }, { lat: 35.3352923, lng: 127.2200991 }));
  expect(result.err).toBeUndefined();
  expect(result.km).toBeGreaterThan(20);
  expect(result.km).toBeLessThan(80);
  expect(overpassRequests).toBe(0);
  await context.close();
  await browser.close();
});

test('regional water tiles follow the Geum River through Daecheong Lake', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  let overpassRequests = 0;
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => { overpassRequests++; return route.abort(); });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(() => waterRoute(
    { lat: 36.3705035, lng: 127.6126488 }, { lat: 36.4688551, lng: 127.4823579 }));
  expect(result.err).toBeUndefined();
  expect(result.km).toBeGreaterThan(15);
  expect(result.km).toBeLessThan(60);
  expect(overpassRequests).toBe(0);
  await context.close();
  await browser.close();
});

test('regional water tiles connect Chungju Dam to Danyang without a lake-specific file', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  await context.route(/\/chungju_water\.geojson(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => route.abort());
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(() => waterRoute(
    { lat: 36.9978073, lng: 128.0046763 }, { lat: 36.930608379851996, lng: 128.24650165496178 }));
  expect(result.err).toBeUndefined();
  expect(result.km).toBeGreaterThan(30);
  const shoreline = JSON.parse(fs.readFileSync(path.join(root, 'chungju_water.geojson'), 'utf8')).features[0].geometry.coordinates;
  const inRing = (point, ring) => {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const a = ring[i], b = ring[j];
      if ((a[1] > point[0]) !== (b[1] > point[0]) &&
        point[1] < (b[0] - a[0]) * (point[0] - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
    }
    return inside;
  };
  let drySamples = 0, firstDry = null, lastDry = null;
  for (let i = 1; i < result.waterCoords.length; i++) {
    const a = result.waterCoords[i - 1], b = result.waterCoords[i];
    const steps = Math.max(1, Math.ceil(Math.hypot((a[0] - b[0]) * 111000, (a[1] - b[1]) * 88000) / 30));
    for (let k = 0; k <= steps; k++) {
      const t = k / steps, point = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
      if (!inRing(point, shoreline[0]) || shoreline.slice(1).some((ring) => inRing(point, ring))) { drySamples++; firstDry ||= point; lastDry = point; }
    }
  }
  expect({ drySamples, firstDry, lastDry }).toEqual({ drySamples: 0, firstDry: null, lastDry: null });
  await context.close();
  await browser.close();
});

test('Owol bridge route follows its local mapped channel when Overpass is unavailable', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  let overpassRequests = 0;
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => { overpassRequests++; return route.abort(); });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(() => waterRoute({ lat: 37.983002, lng: 127.644284 }, { lat: 37.986, lng: 127.654 }));
  expect(result.err).toBeUndefined();
  expect(result.coords.some((point) => point[0] < 37.979 && point[1] > 127.649)).toBe(true);
  expect(result.coords.some((point) => point[1] > 127.656)).toBe(true);
  expect(result.km).toBeGreaterThan(1.8);
  expect(result.access[0][0]).toEqual([37.983002, 127.644284]);
  expect(Math.abs(result.access[0][1][1] - 127.644284)).toBeLessThan(0.001);
  const downstream = await page.evaluate(() => waterRoute({ lat: 37.9826, lng: 127.6400 }, { lat: 37.97486, lng: 127.6760 }));
  expect(downstream.err).toBeUndefined();
  expect(downstream.coords.some((point) => point[0] < 37.979 && point[1] > 127.649)).toBe(true);
  expect(downstream.coords.some((point) => point[1] > 127.675)).toBe(true);
  expect(downstream.km).toBeGreaterThan(3);
  expect(overpassRequests).toBe(0);
  await context.close();
  await browser.close();
});

test('Soyang Lake launching-site legs remain routable without Overpass', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  let overpassRequests = 0;
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => { overpassRequests++; return route.abort(); });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  // Coordinates of the registered 소양강댐 → 수인리 → 하수내리 → 관대리 launch sites.
  const points = [[37.95186616000597, 127.81570071000591], [38.02267036732603, 127.93841025449382],
    [38.00130580915737, 128.04752590884402], [38.017033683400605, 128.10287871388883]];
  const water = (await (await page.request.get(baseURL + '/soyang_water.geojson')).json()).features[0].geometry.coordinates;
  let totalKm = 0;
  function inRing(point, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const a = ring[i], b = ring[j];
      if ((a[1] > point[0]) !== (b[1] > point[0]) &&
        point[1] < (b[0] - a[0]) * (point[0] - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
    }
    return inside;
  }
  for (let i = 1; i < points.length; i++) {
    const result = await page.evaluate(([a, b]) => waterRoute(
      { lat: a[0], lng: a[1] }, { lat: b[0], lng: b[1] }), [points[i - 1], points[i]]);
    expect(result.err, `Soyang leg ${i}`).toBeUndefined();
    expect(result.km, `Soyang leg ${i}`).toBeGreaterThan(5);
    expect(result.coords.length, `Soyang leg ${i}`).toBeGreaterThan(10);
    totalKm += result.km;
    const path = result.waterCoords;
    let landSamples = 0;
    for (let k = 1; k < path.length; k++) {
      const a = path[k - 1], b = path[k];
      const steps = Math.max(1, Math.ceil(Math.hypot((a[0] - b[0]) * 111000, (a[1] - b[1]) * 88000) / 20));
      for (let n = 0; n <= steps; n++) {
        const t = n / steps, point = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
        if (!inRing(point, water[0]) || water.slice(1).some((ring) => inRing(point, ring))) landSamples++;
      }
    }
    expect(landSamples, `Soyang leg ${i} must stay within mapped water`).toBe(0);
  }
  expect(totalKm).toBeGreaterThan(45);
  expect(totalKm).toBeLessThan(46);
  expect(overpassRequests).toBe(0);
  const attribution = page.locator('.leaflet-control-attribution');
  await expect(attribution).not.toContainText('소양호 물가');
  await expect(attribution).not.toContainText('오월교 물길');
  await expect(attribution.locator('a[href="https://www.openstreetmap.org/copyright"]')).toHaveCount(1);
  const mobile = await context.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await mobile.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const mobileLeg = await mobile.evaluate(([a, b]) => waterRoute(
    { lat: a[0], lng: a[1] }, { lat: b[0], lng: b[1] }), [points[0], points[1]]);
  expect(mobileLeg.err).toBeUndefined();
  expect(mobileLeg.km).toBeGreaterThan(20);
  const mobileAttribution = await mobile.locator('.leaflet-control-attribution').evaluate((el) => {
    const rect = el.getBoundingClientRect();
    return { left: rect.left, right: rect.right, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth, viewportWidth: innerWidth };
  });
  expect(mobileAttribution.left).toBeGreaterThanOrEqual(0);
  expect(mobileAttribution.right).toBeLessThanOrEqual(mobileAttribution.viewportWidth + 1);
  expect(mobileAttribution.scrollWidth).toBeLessThanOrEqual(mobileAttribution.clientWidth + 1);
  await mobile.close();
  await context.close();
  await browser.close();
});

test('Chungju Dam to Danyang lake route remains connected without Overpass', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  let overpassRequests = 0;
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => { overpassRequests++; return route.abort(); });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  // Chungju Dam cruise launch → Janghoe-ri launch in Danyang.
  const result = await page.evaluate(() => waterRoute(
    { lat: 36.9978073, lng: 128.0046763 },
    { lat: 36.930608379851996, lng: 128.24650165496178 }));
  expect(result.err).toBeUndefined();
  expect(result.km).toBeGreaterThan(30);
  expect(result.km).toBeLessThan(60);
  expect(result.waterCoords.length).toBeGreaterThan(100);
  const water = (await (await page.request.get(baseURL + '/chungju_water.geojson')).json()).features[0].geometry.coordinates;
  function inRing(point, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const a = ring[i], b = ring[j];
      if ((a[1] > point[0]) !== (b[1] > point[0]) &&
        point[1] < (b[0] - a[0]) * (point[0] - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
    }
    return inside;
  }
  let landSamples = 0;
  for (let i = 1; i < result.waterCoords.length; i++) {
    const a = result.waterCoords[i - 1], b = result.waterCoords[i];
    const steps = Math.max(1, Math.ceil(Math.hypot((a[0] - b[0]) * 111000, (a[1] - b[1]) * 88000) / 30));
    for (let k = 0; k <= steps; k++) {
      const t = k / steps, point = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
      if (!inRing(point, water[0]) || water.slice(1).some((ring) => inRing(point, ring))) landSamples++;
    }
  }
  expect(landSamples).toBe(0);
  const danyangTown = await page.evaluate(() => waterRoute(
    { lat: 36.9978073, lng: 128.0046763 }, { lat: 36.977907, lng: 128.371489 }));
  expect(danyangTown.err).toBeUndefined();
  expect(danyangTown.km).toBeGreaterThan(result.km);
  const damShore = await page.evaluate(() => waterRoute(
    { lat: 37.009403, lng: 127.98892 }, { lat: 36.977907, lng: 128.371489 }));
  expect(damShore.err).toBeUndefined();
  expect(damShore.km).toBeGreaterThan(40);
  expect(overpassRequests).toBe(0);
  await context.close();
  await browser.close();
});

test('signup and Soyang participation forms ask for a Canoemap username, not a cafe nickname', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const width of [390, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 844 }, isMobile: width < 500, hasTouch: width < 500 });
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#nickInput')).toHaveAttribute('aria-label', '카누맵 사용자명');
    await expect(page.locator('#nickModal .signup-lead')).toContainText('카누맵에서 사용할 사용자명');
    await page.goto(baseURL + '/soyang-travers/', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('label[for="userName"]')).toHaveText('카누맵 사용자명');
    await expect(page.locator('#cafeNick')).toHaveCount(0);
    await page.close();
  }
  await browser.close();
});

test('expedition direct links open the course detail on desktop and mobile', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500 });
    await page.route('**/comments?*', route => route.fulfill({ json: { comments: [] } }));
    await page.goto(baseURL + '/?course=1&detail=1', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#pmodal')).toHaveClass(/open/, { timeout: 10000 });
    await expect(page.locator('#pmTitle')).toContainText('마이카누 엑스페디션 #1');
    await page.close();
  }
  await browser.close();
});

test('registered expedition direct link opens its detail after loading the route', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await page.route('**/courses?shared=1790000000011', route => route.fulfill({ json: [{
    id: 1790000000011, owner: 'admin', name: '엑스페디션#11 북한강', km: 25.13,
    coords: [[38.0, 127.7], [37.99, 127.69]],
  }] }));
  await page.route('**/comments?*', route => route.fulfill({ json: { comments: [] } }));
  await page.goto(baseURL + '/?course=k1790000000011&detail=1', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#pmodal')).toHaveClass(/open/, { timeout: 10000 });
  await expect(page.locator('#pmTitle')).toContainText('마이카누 엑스페디션 #11');
  await browser.close();
});

test('course legend has one parent checkbox and no subcategory controls on desktop and mobile', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const width of [390, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 844 }, isMobile: width < 500, hasTouch: width < 500 });
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => hideGate());
    const label = page.locator('.leaflet-control-layers-overlays label').filter({ hasText: '카누잉 코스' });
    await page.locator('.lc-title').click();
    await expect(label).toBeVisible();
    await expect(label.locator('input[type="checkbox"]')).toHaveCount(1);
    await expect(page.locator('.lc-course-options, [data-course-pref]')).toHaveCount(0);
    const bounds = await label.evaluate((el) => {
      const rect = el.getBoundingClientRect();
      return { left: rect.left, right: rect.right, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth };
    });
    expect(bounds.left).toBeGreaterThanOrEqual(0);
    expect(bounds.right).toBeLessThanOrEqual(width);
    expect(bounds.scrollWidth).toBeLessThanOrEqual(bounds.clientWidth + 1);
    await page.close();
  }
  await browser.close();
});

test('reversed expedition routes show the correct start and finish on desktop and mobile', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500 });
    await page.route('**/comments?*', route => route.fulfill({ json: { comments: [] } }));
    for (const [id, expected] of [
      ['2', { start: [36.930608379851996, 128.24650165496178], end: [36.95154116554876, 128.11069884126834], km: 29.5 }],
      ['5', { start: [35.95299045721784, 127.52921398387444], end: [36.003155387251404, 127.62041703287937], km: 22.2 }],
      ['6', { start: [36.347173048499286, 127.66456608011299], end: [36.37801969613553, 127.63780162082743], km: 18.5 }],
      ['8', { start: [36.11553689204659, 127.59394117828307], end: [36.15960538756281, 127.6938428759828], km: 16.8 }],
    ]) {
      await page.goto(baseURL + '/?course=' + id + '&detail=1', { waitUntil: 'domcontentloaded' });
      await expect(page.locator('#pmodal')).toHaveClass(/open/, { timeout: 10000 });
      const course = await page.evaluate(id => {
        const c = _courseByCid[id];
        return { start: c.coords[0], end: c.coords[c.coords.length - 1], km: c.km };
      }, id);
      expect(course).toEqual(expected);
    }
    await page.close();
  }
  await browser.close();
});

test('waterplay legend explains both marker colors inline without a duplicate footer', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const context = await browser.newContext({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500 });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => { document.querySelector('#gate').style.display = 'none'; document.body.classList.remove('gate-open'); });
    await page.locator('.lc-title').click();
    const label = page.locator('.lc-waterplay-label');
    await expect(label).toBeVisible();
    await expect(label).toContainText('물놀이관리지역');
    await expect(label).toContainText('일반');
    await expect(label).toContainText('위험');
    expect(await label.locator('.wp-key-dot').count()).toBe(2);
    expect(await label.locator('.wp-key-dot').first().evaluate(el => getComputedStyle(el).borderTopColor)).toBe('rgb(25, 118, 210)');
    expect(await label.locator('.wp-key-dot').last().evaluate(el => getComputedStyle(el).borderTopColor)).toBe('rgb(211, 47, 47)');
    expect(await page.locator('.lc-key').count()).toBe(0);
    const control = page.locator('.leaflet-control-layers');
    const bounds = await control.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(viewport.width);
    expect(await label.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    expect(errors).toEqual([]);
    await context.close();
  }
  await browser.close();
});

test('long course hover labels stay readable near map edges', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const context = await browser.newContext({ viewport });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => { document.querySelector('#gate').style.display = 'none'; document.body.classList.remove('gate-open'); });
    for (const x of [28, viewport.width / 2, viewport.width - 28]) {
      const metrics = await page.evaluate(async x => {
        if (window.__testCourseTip) map.removeLayer(window.__testCourseTip);
        window.__testCourseTip = L.tooltip({ className: 'course-hover-tooltip', direction: 'auto', pane: 'courseTooltipPane' })
          .setContent('<b>북한강 종주 #6 - 가평 자라섬 ~ 가평 청평댐</b> 26.63km')
          .setLatLng(map.containerPointToLatLng([x, 350])).addTo(map);
        await new Promise(resolve => requestAnimationFrame(resolve));
        const box = window.__testCourseTip.getElement().getBoundingClientRect();
        return { x: box.x, width: box.width, height: box.height };
      }, x);
      expect(metrics.width).toBeGreaterThan(150);
      expect(metrics.height).toBeLessThan(100);
      expect(metrics.x).toBeGreaterThanOrEqual(0);
      expect(metrics.x + metrics.width).toBeLessThanOrEqual(viewport.width);
    }
    expect(errors).toEqual([]);
    await context.close();
  }
  await browser.close();
});

test('legend choices follow the signed-in member across visits', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: 'legend-member', tok: 'current-test-token', nick: '패들러' })));
  let serverPrefs = { hanaro: false, daiso: true, courses: false, cctv: true };
  const writes = [];
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/profile') && route.request().method() === 'GET') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ profile: { memberId: 'member-legend', nick: '패들러', mypageTourSeen: 1, onboardingVersion: 1, legendPrefs: serverPrefs } }) });
    } else if (url.pathname.endsWith('/profile') && route.request().method() === 'POST') {
      const body = route.request().postDataJSON();
      if (body.action === 'legend-prefs') { writes.push(body); serverPrefs = body.legendPrefs; }
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ profile: { memberId: 'member-legend', nick: '패들러', mypageTourSeen: 1, onboardingVersion: 1, legendPrefs: serverPrefs } }) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: url.pathname.endsWith('/launch-sites') ? JSON.stringify({ items: [], truncated: false }) : '[]' });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined' && _legendPrefsReady && !map.hasLayer(hanaroLayer) && map.hasLayer(cctvLayer), null, { timeout: 10000 });
  await page.evaluate(() => { map.addLayer(hanaroLayer); map.removeLayer(hanaroLayer); });
  await expect.poll(() => writes.length, { timeout: 5000 }).toBe(1);
  expect(writes[0].legendPrefs.hanaro).toBe(false);
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem('mc_legend_prefs_legend-member')).hanaro)).toBe(false);

  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined' && _legendPrefsReady && !map.hasLayer(hanaroLayer), null, { timeout: 10000 });
  expect(errors).toEqual([]);

  // A shared course must be visible for this visit while the member's saved "courses off" choice stays intact.
  await page.goto(baseURL + '/?course=1', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined' && _legendPrefsReady && map.hasLayer(allCoursesGroup), null, { timeout: 10000 });
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem('mc_legend_prefs_legend-member')).courses)).toBe(false);
  expect(serverPrefs.courses).toBe(false);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('the parent course toggle controls all courses while My Page can hide a personal course', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const context = await browser.newContext({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500 });
    await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: 'course-member', tok: 'test-token', nick: '패들러' })));
    let prefs = { courses: true, courseExpedition: true, courseBunbury: true, courseMine: true, courseOther: false };
    let hidden = [];
    await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith('/profile')) {
        if (route.request().method() === 'POST') {
          const body = route.request().postDataJSON();
          if (body.action === 'legend-prefs') prefs = body.legendPrefs;
          if (body.action === 'course-visibility') hidden = body.courseHiddenIds;
        }
        await route.fulfill({ json: { profile: { memberId: 'member-course', nick: '패들러', mypageTourSeen: 1, onboardingVersion: 1, legendPrefs: prefs, courseHiddenIds: hidden } } });
      } else if (url.pathname.endsWith('/courses') && url.searchParams.has('featured')) {
        await route.fulfill({ json: [{ id: 1790000000011, owner: 'admin', name: '엑스페디션 #11 북한강', km: 2, coords: [[38, 127.7], [38.01, 127.71]] }] });
      } else if (url.pathname.endsWith('/courses') && url.searchParams.has('mine')) {
        await route.fulfill({ json: [{ id: 1790000000099, owner: 'course-member', name: '내 주말 코스', km: 2, coords: [[38, 127.7], [38.01, 127.71]] }] });
      } else {
        await route.fulfill({ status: 200, contentType: 'application/json', body: url.pathname.endsWith('/launch-sites') ? JSON.stringify({ items: [], truncated: false }) : '[]' });
      }
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => _kvCourseLayers['1790000000099'] && _kvCourseLayers['1790000000011']);
    expect(await page.evaluate(() => _kvCourseLayers['1790000000099'].grp.hasLayer(_kvCourseLayers['1790000000099'].ls[1]))).toBe(true);
    expect(await page.evaluate(() => (_staticCidLayers['11'] || []).some(entry => entry.grp.hasLayer(entry.l)))).toBe(true);
    await page.locator('.lc-title').click();
    const courseToggle = page.locator('.leaflet-control-layers-overlays label').filter({ hasText: '카누잉 코스' }).locator('input[type="checkbox"]');
    await expect(page.locator('[data-course-pref]')).toHaveCount(0);
    await courseToggle.uncheck();
    expect(await page.evaluate(() => map.hasLayer(allCoursesGroup))).toBe(false);
    await courseToggle.check();
    expect(await page.evaluate(() => map.hasLayer(allCoursesGroup))).toBe(true);
    expect(await page.evaluate(() => _kvCourseLayers['1790000000099'].grp.hasLayer(_kvCourseLayers['1790000000099'].ls[1]))).toBe(true);
    expect(await page.evaluate(() => _kvCourseLayers['1790000000011'].grp.hasLayer(_kvCourseLayers['1790000000011'].ls[1]))).toBe(true);
    await page.evaluate(() => openMyPage());
    await page.getByRole('button', { name: '내 코스', exact: true }).click();
    await page.locator('[data-cvis="1790000000099"]').click();
    await expect.poll(() => hidden).toEqual(['1790000000099']);
    expect(await page.evaluate(() => _kvCourseLayers['1790000000099'].grp.hasLayer(_kvCourseLayers['1790000000099'].ls[1]))).toBe(false);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => _kvCourseLayers['1790000000099'] && _courseHiddenIds.has('1790000000099'));
    expect(await page.evaluate(() => _kvCourseLayers['1790000000099'].grp.hasLayer(_kvCourseLayers['1790000000099'].ls[1]))).toBe(false);
    expect(errors).toEqual([]);
    await context.close();
  }
  await browser.close();
});

test('course pack survives a mobile offline reload', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    serviceWorkers: 'allow',
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));

  await page.goto(baseURL + '/?course=1', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#gate')).toBeHidden({ timeout: 10000 });
  await page.locator('.lc-title').click();
  await expect(page.locator('.offline-base-row #offlineCtl')).toHaveText('📥 만들기');
  expect(await page.locator('#offlineCtl').getAttribute('aria-label')).toBe('오프라인 지도 만들기');
  const offlineBuilderLayout = await page.evaluate(() => {
    const button = document.getElementById('offlineCtl');
    const row = button.closest('label');
    return { inBaseRow: !!row && row.textContent.includes('오프라인 지도'), right: button.getBoundingClientRect().right, viewport: innerWidth };
  });
  expect(offlineBuilderLayout.inBaseRow).toBe(true);
  expect(offlineBuilderLayout.right).toBeLessThanOrEqual(offlineBuilderLayout.viewport);
  await page.locator('#offlineCtl').click();
  await expect(page.locator('#offlineModal')).toHaveClass(/open/);
  await page.locator('#offlineSave').click();
  await expect(page.locator('#offlineStatus')).toContainText('저장됨', { timeout: 45000 });
  await expect(page.locator('#offlineUse')).toBeEnabled();
  const stored = await page.evaluate(async () => {
    const requests = await (await caches.open(_offlinePack.cacheName)).keys();
    return {
      provider: _offlinePack.satellite.provider,
      tiles: _offlinePack.satellite.tiles,
      bytes: _offlinePack.satellite.bytes,
      cachedTiles: requests.filter((request) => request.url.includes('/World_Imagery/MapServer/tile/')).length,
      hasTileLayer: offlineBase.getLayers().some((layer) => layer instanceof L.TileLayer),
    };
  });
  expect(stored.provider).toBe('Esri World Imagery');
  expect(stored.tiles).toBeGreaterThan(0);
  expect(stored.cachedTiles).toBe(stored.tiles);
  expect(stored.bytes).toBeGreaterThan(0);
  expect(stored.hasTileLayer).toBe(true);

  await page.evaluate(() => navigator.serviceWorker.ready);
  await context.setOffline(true);
  await page.reload({ waitUntil: 'domcontentloaded', timeout: 30000 });
  await expect(page.locator('#offlineBanner')).toContainText('오프라인 지도 사용 중', { timeout: 10000 });
  await expect(page.locator('#courseFocusBar')).toHaveClass(/on/, { timeout: 10000 });
  expect(await page.evaluate(() => offlineBase.getLayers().some((layer) => layer instanceof L.TileLayer))).toBe(true);
  await expect.poll(() => page.locator('.leaflet-tile-loaded').count(), { timeout: 10000 }).toBeGreaterThan(0);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('temporary offline fallback does not replace the chosen online basemap', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  await page.route('**/health.txt?*', (route) => route.fulfill({ status: 503, body: 'unavailable' }));
  await page.goto(baseURL + '/?course=1', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => _offlineReady);
  await page.evaluate(async () => {
    await _offlineWrite({ version: 2, savedAt: Date.now(), bounds: { s: 37, w: 127, n: 38, e: 128 },
      roads: { type: 'FeatureCollection', features: [] }, rivers: { type: 'FeatureCollection', features: [] },
      places: [], obstacles: [] });
    localStorage.setItem('mc_basemap', '위성지도');
    localStorage.removeItem('mc_offline_explicit');
  });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => _offlineReady);
  expect(await page.evaluate(() => ({ satellite: map.hasLayer(baseSat), offline: map.hasLayer(offlineBase), saved: localStorage.getItem('mc_basemap') })))
    .toEqual({ satellite: true, offline: false, saved: '위성지도' });

  await context.setOffline(true);
  await page.evaluate(() => _offlineNetworkUi(true));
  expect(await page.evaluate(() => ({ offline: map.hasLayer(offlineBase), saved: localStorage.getItem('mc_basemap') })))
    .toEqual({ offline: true, saved: '위성지도' });
  await context.setOffline(false);
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await page.waitForFunction(() => map.hasLayer(baseSat));
  expect(await page.evaluate(() => map.hasLayer(offlineBase))).toBe(false);

  await page.evaluate(() => { localStorage.setItem('mc_basemap', '오프라인 지도'); localStorage.removeItem('mc_offline_explicit'); });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => _offlineReady);
  expect(await page.evaluate(() => ({ satellite: map.hasLayer(baseSat), offline: map.hasLayer(offlineBase), saved: localStorage.getItem('mc_basemap') })))
    .toEqual({ satellite: true, offline: false, saved: '위성지도' });
  await page.evaluate(() => { localStorage.setItem('mc_basemap', '오프라인 지도'); localStorage.setItem('mc_offline_explicit', '1'); });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => _offlineReady);
  expect(await page.evaluate(() => map.hasLayer(offlineBase))).toBe(true);
  await context.close();
  await browser.close();
});

test('tour offline control does not cover tracker actions', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/?course=1&tour=1', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#gate')).toBeHidden({ timeout: 10000 });
  const boxes = await page.evaluate(() => ({
    offline: document.querySelector('#offlineCtl').getBoundingClientRect().toJSON(),
    actions: document.querySelector('.trip-actions').getBoundingClientRect().toJSON(),
    inBaseRow: !!document.querySelector('.offline-base-row #offlineCtl'),
  }));
  const overlaps = boxes.offline.left < boxes.actions.right && boxes.offline.right > boxes.actions.left
    && boxes.offline.top < boxes.actions.bottom && boxes.offline.bottom > boxes.actions.top;
  expect(overlaps).toBe(false);
  expect(boxes.inBaseRow).toBe(true);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('Japanese lake names appear only on the satellite map', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined' && JAPAN_LAKES.length > 0, null, { timeout: 10000 });
  await expect(page.locator('.cafecard')).toHaveCount(0);
  expect(await page.locator('#adminActions').evaluate((node) => getComputedStyle(node).display)).toBe('none');

  await page.evaluate(() => {
    hideGate();
    map.invalidateSize();
    if (map.hasLayer(baseOSM)) map.removeLayer(baseOSM);
    if (!map.hasLayer(baseSat)) baseSat.addTo(map);
    map.setView([35.262441, 136.079407], 8);
  });
  await page.waitForFunction(() => Math.abs(map.getCenter().lng - 136.079407) < 0.1
    && japanLakeLabels.getLayers().length > 0, null, { timeout: 10000 });
  const satellite = await page.evaluate(() => ({
      sourceCount: JAPAN_LAKES.length,
      visibleLabels: japanLakeLabels.getLayers().length,
      text: Array.from(document.querySelectorAll('.jp-lake-label span')).map((node) => node.textContent),
    }));
  expect(satellite.sourceCount).toBeGreaterThanOrEqual(70);
  expect(satellite.visibleLabels).toBeGreaterThan(0);
  expect(satellite.text).toContain('비와호');

  const general = await page.evaluate(() => {
    map.removeLayer(baseSat);
    baseOSM.addTo(map);
    _renderJapanLakeLabels();
    return japanLakeLabels.getLayers().length;
  });
  expect(general).toBe(0);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('one world is centered on Korea with the Americas on the right', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const device of [
    { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
    { viewport: { width: 1280, height: 800 }, isMobile: false, hasTouch: false },
  ]) {
    const context = await browser.newContext(device);
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => typeof map !== 'undefined' && !!baseOSM);
    const result = await page.evaluate(() => {
      hideGate();
      map.setView([0,720],map.getMinZoom(),{animate:false});
      const view=map.getBounds(),centerX=map.latLngToContainerPoint([0,ASIA_WORLD_CENTER]).x,americaX=map.latLngToContainerPoint([0,260]).x;
      return {
        viscosity: map.options.maxBoundsViscosity,
        west: map.options.maxBounds.getWest(),
        east: map.options.maxBounds.getEast(),
        width: map.options.maxBounds.getEast()-map.options.maxBounds.getWest(),
        asiaOffset: Math.abs(ASIA_WORLD_CENTER-(map.options.maxBounds.getWest()+map.options.maxBounds.getEast())/2),
        koreaNearCenter: Math.abs(127.5-ASIA_WORLD_CENTER)<=25,
        americaOnRight: WORLD_BOUNDS.contains([0,260])&&!WORLD_BOUNDS.contains([0,-100]),
        viewportSpan: view.getEast()-view.getWest(),
        fullWorldVisible: view.getEast()-view.getWest()>=359.9,
        americaOnScreenRight: americaX>centerX&&americaX<=map.getSize().x,
        minZoom: map.getMinZoom(),
        mapWidth: map.getSize().x,
        zoomSnap: map.options.zoomSnap,
        wheelPxPerZoomLevel: map.options.wheelPxPerZoomLevel,
        centerLng: map.getCenter().lng,
      };
    });
    expect(result).toMatchObject({ viscosity: 1, west: -30, east: 330, width: 360, asiaOffset: 0, koreaNearCenter: true, americaOnRight: true, fullWorldVisible: true, americaOnScreenRight: true, zoomSnap: 0, wheelPxPerZoomLevel: 30 });
    expect(result.viewportSpan).toBeLessThanOrEqual(360.02);
    expect(result.minZoom).toBeCloseTo(Math.log2(result.mapWidth / 256), 5);
    expect(result.centerLng).toBeGreaterThanOrEqual(-30);
    expect(result.centerLng).toBeLessThanOrEqual(330);
    expect(errors).toEqual([]);
    await context.close();
  }
  await browser.close();
});

test('member place suggestions omit the administrator-only candidate category', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500 });
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => {
      hideGate();
      setUser({ uid: 'test-member', tok: 'test-token' });
      window._curAddr = { lat: 37.5, lng: 127.5, name: '제안 위치' };
      suggestPlace();
    });
    await expect(page.locator('#sgSeg .seg-b')).toHaveCount(3);
    expect(await page.locator('#sgSeg .seg-b').evaluateAll(nodes => nodes.map(node => node.dataset.v))).toEqual(['런칭/랜딩', '지형지물', '기타']);
    await page.close();
  }
  await browser.close();
});

test('candidate promotion persists in the unified place override', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.addInitScript(() => {
    localStorage.setItem('mc_user', JSON.stringify({ uid: 'admin-user', tok: 'current-test-token', nick: '관리자' }));
    localStorage.setItem('mc_admin', 'test-admin-key');
  });
  const writes = [];
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/admincheck')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true }) });
    } else if (url.pathname.endsWith('/profile')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ profile: { nick: '관리자', mypageTourSeen: 1 } }) });
    } else if (url.pathname.endsWith('/launch-sites')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [
        { id: 'candidate-test', name: '후보지 테스트', memo: '', lat: 36.3, lng: 127.8, cat: 'candidate', rv: false, rvline: null },
      ], truncated: false }) });
    } else if (url.pathname.endsWith('/placeover') && route.request().method() === 'POST') {
      writes.push(route.request().postDataJSON());
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true }) });
    } else if (url.pathname.endsWith('/admin-sheet-link')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, url: '' }) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: url.searchParams.has('over') ? '{}' : '[]' });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => isAdmin() && !!_placeMarkerById['candidate-test'], null, { timeout: 10000 });
  await page.evaluate(() => setPlaceKind('candidate-test', 'canoe', true));
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0]).toMatchObject({ id: 'candidate-test', cat: 'canoe' });
  const promoted = await page.evaluate(() => ({
    kind: _placeMarkerById['candidate-test'].cat,
    label: _placeMarkerById['candidate-test'].rec.cat,
    saved: _placeOver['candidate-test'].cat,
  }));
  expect(promoted).toEqual({ kind: 'canoe', label: '런칭/랜딩', saved: 'canoe' });

  await page.evaluate(() => {
    openPlaceModal(_placeMarkerById['candidate-test'].rec);
    editPlace();
    document.querySelector('#peName').value = '정식 런칭지';
    savePlaceEdit();
  });
  await expect.poll(() => writes.length).toBe(2);
  expect(writes[1]).toMatchObject({ id: 'candidate-test', name: '정식 런칭지', cat: 'canoe' });

  await page.evaluate(() => {
    closePlaceModal();
    _lastCourse = { km: 1.2, coords: [[36.3, 127.8], [36.31, 127.81]], segments: [] };
    openCourseModal('add');
  });
  await expect(page.locator('#cmPalette .cm-color')).toHaveCount(24);
  const paletteLayout = await page.locator('#cmPalette').evaluate((node) => ({
    columns: getComputedStyle(node).gridTemplateColumns.split(' ').length,
    fits: node.scrollWidth <= node.clientWidth,
  }));
  expect(paletteLayout).toEqual({ columns: 6, fits: true });
  await page.locator('#cmPalette .cm-color[data-color="#c2185b"]').click();
  await expect(page.locator('#cmPalette .cm-color[data-color="#c2185b"]')).toHaveAttribute('aria-pressed', 'true');
  expect(await page.evaluate(() => _cmColor())).toBe('#c2185b');
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('Yangyang Namdaecheon shared view uses one connected river', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/?river=' + encodeURIComponent('양양남대천') + '&riverAt=38.05,128.64', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => _riverFeatures.length > 0 && document.querySelector('#riverFocusBar')?.classList.contains('on'), null, { timeout: 15000 });
  const state = await page.evaluate(() => {
    const features = _riverFeatures.filter((feature) => feature.properties.name === '양양남대천');
    return {
      features: features.length,
      components: _riverComponents(features, '양양남대천').length,
      coords: features[0].geometry.coordinates.length,
      highlightLayers: _riverSearchFocus.getLayers().length,
      waveMarks: document.querySelectorAll('.river-wave-icon').length,
      label: document.querySelector('#riverFocusBar .river-focus-name').textContent,
    };
  });
  expect(state).toMatchObject({ features: 1, components: 1, coords: 213, highlightLayers: 3, label: '양양남대천' });
  expect(state.waveMarks).toBeGreaterThan(0);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('river share builds a full-size waterway map preview and uses its share URL', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const width of [390, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 844 }, isMobile: width < 500, hasTouch: width < 500 });
    let body;
    await page.route('**/river-share', async route => {
      body = route.request().postDataJSON();
      await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' },
        body: JSON.stringify({ ok: true, id: 'r12345678901234567890', url: 'https://worker.example/r/r12345678901234567890' }) });
    });
    await page.goto(baseURL + '/?river=' + encodeURIComponent('양양남대천') + '&riverAt=38.05,128.64', { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => _riverFeatures.length > 0 && !!_riverShareSelection, null, { timeout: 15000 });
    const result = await page.evaluate(async () => {
      const selection = _riverShareSelection, coords = selection.features[0].geometry.coordinates;
      const anchor = coords[Math.floor(coords.length / 2)];
      const url = await _prepareRiverShare('양양남대천', anchor[1], anchor[0]);
      const image = new Image();
      image.src = _drawRiverSharePreview('양양남대천', selection.features, anchor[1], anchor[0]);
      await image.decode();
      const frame = { x: 500, y: 34, w: 650, h: 562 }, points = coords.map(p => [p[1], p[0]]);
      const project = _cpProjection(points, frame), drawn = points.map(project);
      return { url, width: image.naturalWidth, height: image.naturalHeight, imageLength: image.src.length,
        withinFrame: drawn.every(p => p[0] >= frame.x && p[0] <= frame.x + frame.w && p[1] >= frame.y && p[1] <= frame.y + frame.h) };
    });
    expect(result).toMatchObject({ url: 'https://worker.example/r/r12345678901234567890', width: 1200, height: 630, withinFrame: true });
    expect(result.imageLength).toBeGreaterThan(50000);
    expect(body.name).toBe('양양남대천');
    expect(body.img).toMatch(/^data:image\/jpeg;base64,\/9j\//);
    await page.close();
  }
  await browser.close();
});

test('Illicheon shared view reaches the Seomgang confluence', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/?river=' + encodeURIComponent('일리천') + '&riverAt=37.45,127.89', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => _riverFeatures.length > 0 && document.querySelector('#riverFocusBar')?.classList.contains('on'), null, { timeout: 15000 });
  const state = await page.evaluate(() => {
    const confluence = [127.898118, 37.421672];
    const features = _riverFeatures.filter((feature) => feature.properties.name === '일리천');
    const seomgang = _riverFeatures.find((feature) => feature.properties.name === '섬강');
    const coords = features[0].geometry.coordinates;
    return {
      features: features.length,
      components: _riverComponents(features, '일리천').length,
      coords: coords.length,
      last: coords[coords.length - 1],
      seomgangSharesConfluence: seomgang.geometry.coordinates.some((point) => point[0] === confluence[0] && point[1] === confluence[1]),
      highlightLayers: _riverSearchFocus.getLayers().length,
      label: document.querySelector('#riverFocusBar .river-focus-name').textContent,
    };
  });
  expect(state).toEqual({
    features: 1,
    components: 1,
    coords: 83,
    last: [127.898118, 37.421672],
    seomgangSharesConfluence: true,
    highlightLayers: 3,
    label: '일리천',
  });
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('North-connected shared rivers include their North Korea sections', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const cases = [
    { name: '북한강', riverAt: '38.1,127.8', coords: 843, maxLat: 38.83 },
    { name: '임진강', riverAt: '38.1,126.95', coords: 730, maxLat: 39.17 },
    { name: '한탄강', riverAt: '38.2,127.2', coords: 543, maxLat: 38.52 },
    { name: '수입천', riverAt: '38.2,127.95', coords: 213, maxLat: 38.38 },
  ];
  for (const item of cases) {
    await page.goto(baseURL + '/?river=' + encodeURIComponent(item.name) + '&riverAt=' + item.riverAt, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction((name) => _riverFeatures.length > 0
      && document.querySelector('#riverFocusBar .river-focus-name')?.textContent === name, item.name, { timeout: 15000 });
    const state = await page.evaluate((name) => {
      const features = _riverFeatures.filter((feature) => feature.properties.name === name);
      const coords = features[0].geometry.coordinates;
      return {
        features: features.length,
        components: _riverComponents(features, name).length,
        coords: coords.length,
        maxLat: Math.max(...coords.map((point) => point[1])),
        highlightLayers: _riverSearchFocus.getLayers().length,
      };
    }, item.name);
    expect(state.features).toBe(1);
    expect(state.components).toBe(1);
    expect(state.coords).toBe(item.coords);
    expect(state.maxLat).toBeGreaterThan(item.maxLat);
    expect(state.highlightLayers).toBe(3);
  }
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('roadview layer toggle loads visible clickable locations', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: 'current-test-user', tok: 'current-test-token', nick: '테스트' })));
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/profile')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ profile: { nick: '테스트', mypageTourSeen: 1 } }) });
    } else if (url.pathname.endsWith('/launch-sites')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [
        { id: 'rv-test', name: '로드뷰 테스트', memo: '', lat: 36.4, lng: 127.8, cat: 'canoe', rv: true, rvline: null },
        { id: 'no-rv-test', name: '로드뷰 없음', memo: '', lat: 36.41, lng: 127.81, cat: 'canoe', rv: false, rvline: null },
      ], truncated: false }) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#gate')).toBeHidden({ timeout: 10000 });
  await page.waitForFunction(() => Object.keys(_roadviewPlaceIds).length === 1, null, { timeout: 10000 });
  await page.locator('.lc-title').click();
  const toggle = page.locator('.leaflet-control-layers-overlays label').filter({ hasText: '로드뷰 구간' });
  await toggle.click();
  await page.waitForFunction(() => map.hasLayer(roadviewLayer));
  await expect(page.locator('#hint')).toContainText('로드뷰 가능 장소 1곳 표시', { timeout: 10000 });
  const state = await page.evaluate(() => {
    const item = roadviewLayer.getLayers()[0];
    const children = item.getLayers();
    const dot = children.find((layer) => layer instanceof L.CircleMarker);
    return {
      locations: roadviewLayer.getLayers().length,
      line: children.some((layer) => layer instanceof L.Polyline && !(layer instanceof L.CircleMarker)),
      dot: !!dot,
      dotPixels: dot?._map ? dot._radius * 2 : 0,
      rendered: !!dot?._renderer?._container?.isConnected,
      visible: map.hasLayer(roadviewLayer),
    };
  });
  expect(state).toEqual({ locations: 1, line: true, dot: true, dotPixels: 10, rendered: true, visible: true });
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('explicit member registration requires both consents', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: '4936913088', tok: 'mc2.test', nick: '카카오닉', kakaoNick: '카카오닉' })));
  let registration = null;
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/profile') && route.request().method() === 'GET') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, profile: null, registrationRequired: true, suggestedNick: '기존닉네임' }) });
    } else if (url.pathname.endsWith('/profile') && route.request().method() === 'POST') {
      registration = route.request().postDataJSON();
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, profile: { memberId: 'a1b2c3d4e5f60708', nick: registration.nick, t: Date.now(), mypageTourSeen: 1 } }) });
    } else if (url.pathname.endsWith('/launch-sites')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], truncated: false }) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#nickModal')).toHaveClass(/open/);
  await expect(page.locator('#nickInput')).toHaveValue('기존닉네임');
  await page.locator('#nickOk').click();
  await expect(page.locator('#nickMsg')).toContainText('필수 동의 두 항목');
  await page.locator('#termsAgree').check();
  await page.locator('#privacyAgree').check();
  await page.locator('#nickOk').click();
  await expect(page.locator('#nickMsg')).toContainText('시·도');
  await page.locator('#signupWeekend [data-w="province"]').selectOption('경기도');
  await page.locator('#signupWeekend [data-w="city"]').selectOption('성남시');
  await page.locator('#signupWeekend [data-w="styles"] input[value="calm"]').check();
  await page.locator('#signupWeekend [data-w="gear"] input[value="none"]').check();
  await page.locator('#nickOk').click();
  await expect(page.locator('#nickModal')).not.toHaveClass(/open/);
  expect(registration).toMatchObject({ nick: '기존닉네임', termsAgreed: true, privacyAgreed: true, dev: '모바일' });
  expect(JSON.stringify(registration)).toContain('4936913088'); // provider ID is transient request data only
  await context.close();
  await browser.close();
});

test('members can change nickname in My Page and see the 14-day lock on desktop and mobile', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const mobile of [false, true]) {
    const context = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 900 }, isMobile: mobile, hasTouch: mobile });
    await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: 'nick-user', tok: 'test-token', nick: '기존이름' })));
    let profile = { memberId: 'nick-member', nick: '기존이름', t: Date.now(), mypageTourSeen: 1, onboardingVersion: 1, nickChangeAvailableAt: 0 };
    let requestBody;
    await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith('/profile')) {
        if (route.request().method() === 'POST') {
          requestBody = route.request().postDataJSON();
          profile = { ...profile, nick: requestBody.nick, nickChangeAvailableAt: Date.now() + 14 * 86400000 };
        }
        await route.fulfill({ status: 200, json: { ok: true, profile } });
      } else if (url.pathname.endsWith('/launch-sites')) {
        await route.fulfill({ status: 200, json: { items: [], truncated: false } });
      } else await route.fulfill({ status: 200, json: [] });
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.locator('#mypageA').click();
    await expect(page.locator('#myModal .my-head')).toBeVisible();
    if (mobile) {
      await page.setViewportSize({ width: 390, height: 560 });
      const layout = await page.evaluate(() => {
        const modal = document.querySelector('#myModal .pmodal').getBoundingClientRect();
        const head = document.querySelector('#myModal .my-head').getBoundingClientRect();
        const close = document.querySelector('#myModal .pmodal-x').getBoundingClientRect();
        return { modalTop: modal.top, headTop: head.top, closeTop: close.top, closeBottom: close.bottom, viewportHeight: innerHeight };
      });
      expect(layout.modalTop).toBeGreaterThan(0);
      expect(layout.headTop).toBeGreaterThanOrEqual(layout.modalTop);
      expect(layout.closeTop).toBeGreaterThanOrEqual(0);
      expect(layout.closeBottom).toBeLessThan(layout.viewportHeight);
    }
    await expect(page.locator('#myNickEdit')).toBeVisible();
    await expect(page.locator('#myNickForm')).toBeHidden();
    await page.locator('#myNickEdit').click();
    await page.locator('#myNickInput').fill('새이름');
    await page.locator('#myNickForm button[type=submit]').click();
    await expect(page.locator('#mypageA')).toHaveText('새이름');
    await expect(page.locator('#myNickEdit')).toBeDisabled();
    await expect(page.locator('.my-nick-note')).toContainText('다음 변경 가능');
    expect(requestBody).toMatchObject({ action: 'change-nick', nick: '새이름', id: 'nick-user' });
    expect(await page.locator('#myBody').evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    expect(errors).toEqual([]);
    await context.close();
  }
  await browser.close();
});

test('My Page header and close control stay visible in short mobile Safari viewport', async () => {
  const browser = await webkit.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 560 }, isMobile: true, hasTouch: true });
  await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: 'safari-member', tok: 'test-token', nick: '회원' })));
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/profile')) await route.fulfill({ status: 200, json: { ok: true, profile: { memberId: 'safari-member', nick: '회원', t: Date.now(), mypageTourSeen: 1, onboardingVersion: 1 } } });
    else if (url.pathname.endsWith('/launch-sites')) await route.fulfill({ status: 200, json: { items: [], truncated: false } });
    else await route.fulfill({ status: 200, json: [] });
  });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.locator('#mypageA').click();
  await expect(page.locator('#myModal .my-head')).toBeVisible();
  const layout = await page.evaluate(() => {
    const modal = document.querySelector('#myModal .pmodal').getBoundingClientRect();
    const head = document.querySelector('#myModal .my-head').getBoundingClientRect();
    const close = document.querySelector('#myModal .pmodal-x').getBoundingClientRect();
    return { modalTop: modal.top, headTop: head.top, closeTop: close.top, closeBottom: close.bottom, viewportHeight: innerHeight };
  });
  expect(layout.modalTop).toBeGreaterThan(0);
  expect(layout.headTop).toBeGreaterThanOrEqual(layout.modalTop);
  expect(layout.closeTop).toBeGreaterThanOrEqual(0);
  expect(layout.closeBottom).toBeLessThan(layout.viewportHeight);
  const shifted = await page.evaluate(() => {
    syncMyPageViewport({ offsetTop: 70, offsetLeft: 0, width: 390, height: 480 });
    return { overlayTop: document.querySelector('#myModal').getBoundingClientRect().top,
      headTop: document.querySelector('#myModal .my-head').getBoundingClientRect().top };
  });
  expect(shifted.overlayTop).toBe(70);
  expect(shifted.headTop).toBeGreaterThan(70);
  await context.close();
  await browser.close();
});

test('withdrawal immediately hides the map and returning withdrawn members cannot register again', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.addInitScript(() => { if (!localStorage.getItem('mc_withdrawn_v1')) localStorage.setItem('mc_user', JSON.stringify({ uid: 'withdraw-user', tok: 'test-token', nick: '테스트회원' })); });
  let withdrawn = false;
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/profile') && route.request().method() === 'GET') {
      await route.fulfill({ status: withdrawn ? 403 : 200, contentType: 'application/json', body: JSON.stringify(withdrawn
        ? { ok: false, error: 'withdrawn-member' }
        : { ok: true, profile: { memberId: 'withdraw-member', nick: '테스트회원', onboardingVersion: 1 } }) });
    } else if (url.pathname.endsWith('/profile') && route.request().method() === 'POST') {
      const body = route.request().postDataJSON();
      if (body.action === 'withdraw') withdrawn = true;
      await route.fulfill({ status: withdrawn ? (body.action === 'withdraw' ? 200 : 403) : 200, contentType: 'application/json', body: JSON.stringify(body.action === 'withdraw' ? { ok: true, status: 'withdrawn' } : { ok: false, error: 'withdrawn-member' }) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#memberBlocked')).not.toBeVisible();
  await page.locator('#mypageA').click();
  await expect(page.locator('.my-withdraw-note')).toContainText('바로 재가입할 수 없습니다');
  await expect(page.locator('.my-withdraw-note a')).toHaveAttribute('href', 'mailto:crowd@kakao.com');
  page.once('dialog', (dialog) => dialog.accept());
  await page.locator('#myWithdraw').click();
  await expect(page.locator('#memberBlocked')).toBeVisible();
  await expect(page.locator('#memberBlockedTitle')).toHaveText('회원 탈퇴가 완료되었습니다');
  await expect(page.locator('#memberBlockedMail')).toBeVisible();
  await expect(page.locator('#map')).toBeHidden();
  for (const width of [320, 390, 1280]) {
    await page.setViewportSize({ width, height: 844 });
    const layout = await page.locator('.member-block-card').evaluate((node) => {
      const r = node.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, overflowX: node.scrollWidth > node.clientWidth + 1, viewportWidth: innerWidth, viewportHeight: innerHeight };
    });
    expect(layout.left).toBeGreaterThanOrEqual(0);
    expect(layout.right).toBeLessThanOrEqual(layout.viewportWidth);
    expect(layout.top).toBeGreaterThanOrEqual(0);
    expect(layout.bottom).toBeLessThanOrEqual(layout.viewportHeight);
    expect(layout.overflowX).toBe(false);
  }
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.locator('#memberBlockedTitle')).toHaveText('탈퇴한 계정입니다');
  await expect(page.locator('#map')).toBeHidden();
  await expect(page.locator('#nickModal')).not.toHaveClass(/open/);

  await page.evaluate(() => {
    localStorage.setItem('mc_user', JSON.stringify({ uid: 'withdraw-user', tok: 'test-token', nick: '테스트회원' }));
    localStorage.removeItem('mc_withdrawn_v1');
  });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.locator('#memberBlockedTitle')).toHaveText('탈퇴한 계정입니다');
  await expect(page.locator('#map')).toBeHidden();
  await expect(page.locator('#nickModal')).not.toHaveClass(/open/);
  await context.close();
  await browser.close();
});

test('new-member tutorial is short, skippable, and responsive', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const device of [
    { name: 'mobile', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, expected: '더블탭', hint: '지도를 더블탭하면 장소 기본정보를 볼 수 있어요' },
    { name: 'desktop', viewport: { width: 1280, height: 800 }, isMobile: false, hasTouch: false, expected: '우클릭', hint: '지도를 우클릭하면 장소 기본정보를 볼 수 있어요' },
  ]) {
    const context = await browser.newContext({ viewport: device.viewport, isMobile: device.isMobile, hasTouch: device.hasTouch });
    await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: '123', tok: 'test-token', nick: '신규회원' })));
    let dismissal = null;
    await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith('/profile') && route.request().method() === 'GET') {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, profile: { memberId: 'new-member', nick: '신규회원', onboardingVersion: 0 } }) });
      } else if (url.pathname.endsWith('/profile') && route.request().method() === 'POST') {
        dismissal = route.request().postDataJSON();
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, profile: { memberId: 'new-member', nick: '신규회원', onboardingVersion: 1, onboardingStatus: dismissal.outcome } }) });
      } else if (url.pathname.endsWith('/launch-sites')) {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], truncated: false }) });
      } else {
        await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
      }
    });
    const page = await context.newPage();
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('#onboardingTour')).toHaveClass(/open/);
    await expect(page.locator('#hint')).toHaveText(device.hint);
    await expect(page.locator('#onboardCount')).toHaveText('1 / 4');
    await page.locator('#onboardNext').click();
    await expect(page.locator('#onboardText')).toContainText(device.expected);
    await page.locator('#onboardNext').click();
    await page.locator('#onboardNext').click();
    await expect(page.locator('#onboardCount')).toHaveText('4 / 4');
    await expect(page.locator('#onboardTitle')).toHaveText('질문과 건의는 오픈채팅에서');
    await expect(page.locator('#onboardText')).toContainText('오류 제보나 새로운 기능을 건의');
    await expect(page.locator('#onboardChat')).toBeVisible();
    await expect(page.locator('#onboardChat')).toHaveAttribute('href', 'https://open.kakao.com/o/gcURegPi');
    const box = await page.locator('.onboard-card').evaluate((node) => {
      const r = node.getBoundingClientRect();
      return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, viewportWidth: innerWidth, viewportHeight: innerHeight, overflowX: node.scrollWidth > node.clientWidth + 1 };
    });
    expect(box.left).toBeGreaterThanOrEqual(0);
    expect(box.right).toBeLessThanOrEqual(box.viewportWidth);
    expect(box.top).toBeGreaterThanOrEqual(0);
    expect(box.bottom).toBeLessThanOrEqual(box.viewportHeight);
    expect(box.overflowX).toBe(false);
    await page.locator('#onboardSkip').click();
    await expect(page.locator('#onboardingTour')).not.toHaveClass(/open/);
    await expect.poll(() => dismissal).not.toBeNull();
    expect(dismissal).toMatchObject({ action: 'onboarding-dismiss', outcome: 'skipped' });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.locator('#onboardingTour')).not.toHaveClass(/open/);
    await context.close();
  }
  await browser.close();
});

test('existing members can replay the complete tutorial', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: 'existing-member', tok: 'test-token', nick: '기존회원' })));
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/profile') && route.request().method() === 'GET') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, profile: { memberId: 'existing-member', nick: '기존회원', onboardingVersion: 1 } }) });
    } else if (url.pathname.endsWith('/launch-sites')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], truncated: false }) });
    } else if (url.searchParams.has('over')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  await page.goto(baseURL + '/?tutorial=1', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#onboardingTour')).toHaveClass(/open/);
  await expect(page.locator('#onboardCount')).toHaveText('1 / 4');
  await page.locator('#onboardNext').click();
  await expect(page.locator('#onboardCount')).toHaveText('2 / 4');
  await page.locator('#onboardNext').click();
  await expect(page.locator('#onboardCount')).toHaveText('3 / 4');
  await page.locator('#onboardNext').click();
  await expect(page.locator('#onboardCount')).toHaveText('4 / 4');
  await expect(page.locator('#onboardChat')).toBeVisible();
  await page.locator('#onboardNext').click();
  await expect(page.locator('#onboardingTour')).not.toHaveClass(/open/);
  expect(new URL(page.url()).searchParams.has('tutorial')).toBe(false);

  await page.locator('#mypageA').click();
  await expect(page.locator('#myModal')).toHaveClass(/open/);
  await expect(page.locator('#myTutorial')).toBeVisible();
  await page.locator('#myTutorial').click();
  await expect(page.locator('#myModal')).not.toHaveClass(/open/);
  await expect(page.locator('#onboardingTour')).toHaveClass(/open/);
  await expect(page.locator('#onboardCount')).toHaveText('1 / 4');
  await context.close();
  await browser.close();
});

test('members see curated expedition courses by default', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  await context.addInitScript(() => localStorage.setItem('mc_user', JSON.stringify({ uid: 'member-123', tok: 'member-token', nick: '회원' })));
  let expeditionRequest = null;
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/profile') && route.request().method() === 'GET') {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, profile: { memberId: 'member-123', nick: '회원', onboardingVersion: 1 } }) });
    } else if (url.pathname.endsWith('/courses') && url.searchParams.has('featured')) {
      expeditionRequest = Object.fromEntries(url.searchParams.entries());
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([
        { id: 'admin-expedition', owner: 'admin', name: '엑스페디션#20 테스트', km: 1.2, coords: [[37.1, 127.1], [37.11, 127.11]] },
      ]) });
    } else if (url.pathname.endsWith('/launch-sites')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], truncated: false }) });
    } else if (url.searchParams.has('over')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => _courseStaticReady && _courseKvReady && !!_kvCourses['admin-expedition'], null, { timeout: 10000 });
  expect(expeditionRequest).toMatchObject({ featured: '1', uid: 'member-123', tok: 'member-token' });
  const initial = await page.evaluate(() => {
    const visibility = (entry) => entry && entry.grp.hasLayer(entry.l);
    const expedition = Array.from(_staticExpeditionCids).flatMap((cid) => _staticCidLayers[cid] || []);
    const other = Object.keys(_staticCidLayers).filter((cid) => !_staticExpeditionCids.has(cid)).flatMap((cid) => _staticCidLayers[cid] || []);
    const kv = _kvCourseLayers['admin-expedition'];
    return {
      expeditionCount: expedition.length,
      allExpeditionsVisible: expedition.length > 0 && expedition.every(visibility),
      otherHidden: other.length > 0 && other.every((entry) => !visibility(entry)),
      adminExpeditionVisible: !!kv && kv.ls.every((layer) => kv.grp.hasLayer(layer)),
    };
  });
  expect(initial).toEqual({ expeditionCount: expect.any(Number), allExpeditionsVisible: true, otherHidden: true, adminExpeditionVisible: true });
  expect(initial.expeditionCount).toBeGreaterThan(0);

  await page.evaluate(() => setFavOnly(true));
  expect(await page.evaluate(() => Array.from(_staticExpeditionCids).flatMap((cid) => _staticCidLayers[cid] || []).every((entry) => !entry.grp.hasLayer(entry.l)))).toBe(true);
  await page.evaluate(() => setFavOnly(false));
  expect(await page.evaluate(() => Array.from(_staticExpeditionCids).flatMap((cid) => _staticCidLayers[cid] || []).every((entry) => entry.grp.hasLayer(entry.l)))).toBe(true);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('measurement labels show segment and cumulative distance at each endpoint', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined' && typeof startMeasure === 'function');
  const draft = await page.evaluate(async () => {
    hideGate();
    const points = [[38.191, 127.812], [38.1845, 127.831], [38.177, 127.85], [38.1665, 127.867]];
    map.fitBounds(L.latLngBounds(points), { padding: [55, 100] });
    measMode = 'straight';
    startMeasure();
    points.forEach((point) => _measPickPoint(L.latLng(point[0], point[1])));
    for (let i = 0; i < 50 && measSegs.length !== 3; i++) await new Promise((resolve) => setTimeout(resolve, 20));
    let cumulative = 0;
    const expected = measSegs.map((segment) => {
      cumulative += segment.km;
      return { segment: _fmtMeasKm(segment.km), cumulative: _fmtMeasKm(cumulative) };
    });
    const labelLayers = measDraft.getLayers().filter((layer) => layer.getElement?.()?.classList.contains('meas-seg-label'));
    const endpointDistances = labelLayers.map((layer, i) => {
      const coords = measSegs[i].coords;
      return map.distance(layer.getLatLng(), coords[coords.length - 1]);
    });
    return { expected, endpointDistances };
  });

  expect(draft.expected).toHaveLength(3);
  expect(draft.endpointDistances.every((distance) => distance < 0.5)).toBe(true);
  await expect(page.locator('.meas-seg-card')).toHaveCount(3);
  for (let i = 0; i < draft.expected.length; i++) {
    const label = page.locator('.meas-seg-card').nth(i);
    await expect(label.locator('.meas-seg-net')).toContainText(`${i + 1}구간 ${draft.expected[i].segment} km`);
    await expect(label.locator('.meas-seg-cum')).toContainText(`Σ 누적 ${draft.expected[i].cumulative} km`);
  }

  await page.evaluate(() => { finishMeasure(); map.closePopup(); });
  await expect(page.locator('.meas-seg-card')).toHaveCount(3);
  await expect(page.locator('.meas-pill')).toHaveCount(1);
  const separated = await page.evaluate(() => {
    const cards = document.querySelectorAll('.meas-seg-card');
    const card = cards[cards.length - 1].getBoundingClientRect();
    const pill = document.querySelector('.meas-pill').getBoundingClientRect();
    return pill.top >= card.bottom;
  });
  expect(separated).toBe(true);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('wide reservoir access routes around land instead of crossing it', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const rivers = { type: 'FeatureCollection', features: [{
    type: 'Feature', properties: { name: '테스트강', kind: 'river' },
    geometry: { type: 'LineString', coordinates: [[127.01, 37.02], [127.01, 36.99]] },
  }] };
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const overpass = { elements: [{
    type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[36.99, 126.995], [37.02, 126.995], [37.02, 127.015], [36.99, 127.015], [36.99, 126.995]]) },
      { role: 'inner', geometry: ring([[36.998, 127.003], [37.004, 127.003], [37.004, 127.008], [36.998, 127.008], [36.998, 127.003]]) },
      { role: 'inner', geometry: ring([[37.0095, 127.00955], [37.0105, 127.00955], [37.0105, 127.00985], [37.0095, 127.00985], [37.0095, 127.00955]]) },
    ],
  }] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(rivers) });
  });
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) });
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof waterRoute === 'function');
  const result = await page.evaluate(async () => {
    const route = await waterRoute({ lat: 37.015, lng: 127.01 }, { lat: 37.0, lng: 127.0 });
    const short = await waterRoute({ lat: 37.012, lng: 127.01 }, { lat: 37.01, lng: 127.0093 });
    function crossesLand(coords, box) {
      for (let i = 1; i < coords.length; i++) {
        const a = coords[i - 1], b = coords[i];
        for (let step = 0; step <= 30; step++) {
          const t = step / 30, p = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
          if (p[0] > box[0] && p[0] < box[2] && p[1] > box[1] && p[1] < box[3]) return true;
        }
      }
      return false;
    }
    return {
      source: route.source, km: route.km, coords: route.coords, access: route.access,
      crossesLand: crossesLand(route.coords, [36.998, 127.003, 37.004, 127.008]),
      short: { coords: short.coords, access: short.access, crossesLand: crossesLand(short.coords, [37.0095, 127.00955, 37.0105, 127.00985]) },
    };
  });
  expect(result.source).toBe('static-river-water');
  expect(result.access).toEqual([]);
  expect(result.crossesLand).toBe(false);
  expect(result.km).toBeGreaterThan(2.55);
  expect(result.coords.some((p) => p[0] > 37.004 || p[0] < 36.998)).toBe(true);
  expect(result.short.access).toEqual([]);
  expect(result.short.coords.length).toBeGreaterThan(3);
  expect(result.short.crossesLand).toBe(false);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('simplified static river shortcut through an island is rejected', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const rivers = { type: 'FeatureCollection', features: [{
    type: 'Feature', properties: { name: '테스트강', kind: 'river' },
    geometry: { type: 'LineString', coordinates: [[126.995, 37.0], [127.015, 37.0]] },
  }] };
  const overpass = { elements: [
    { type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[36.99, 126.99], [37.01, 126.99], [37.01, 127.02], [36.99, 127.02], [36.99, 126.99]]) },
      { role: 'inner', geometry: ring([[36.997, 127.0], [37.003, 127.0], [37.003, 127.01], [36.997, 127.01], [36.997, 127.0]]) },
    ] },
    { type: 'way', id: 2, tags: { waterway: 'river', name: '테스트강' }, geometry: ring([
      [37.0, 126.995], [36.995, 126.998], [36.995, 127.012], [37.0, 127.015],
    ]) },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(rivers) }));
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) }));
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(async () => {
    const route = await waterRoute({ lat: 37.0, lng: 126.996 }, { lat: 37.0, lng: 127.014 });
    const crossesIsland = route.coords.some((a, i) => i && Array.from({ length: 21 }, (_, j) => {
      const b = route.coords[i - 1], t = j / 20;
      const lat = b[0] + (a[0] - b[0]) * t, lon = b[1] + (a[1] - b[1]) * t;
      return lat > 36.997 && lat < 37.003 && lon > 127.0 && lon < 127.01;
    }).some(Boolean));
    return { route, crossesIsland };
  });
  expect(result.route.source).not.toBe('static-river-water');
  expect(result.crossesIsland).toBe(false);
  expect(result.route.km).toBeGreaterThan(2);
  await context.close();
  await browser.close();
});

test('OSM waterway centerline crossing an island is rerouted on water', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const overpass = { elements: [
    { type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[36.99, 126.99], [37.01, 126.99], [37.01, 127.02], [36.99, 127.02], [36.99, 126.99]]) },
      { role: 'inner', geometry: ring([[36.997, 127.0], [37.003, 127.0], [37.003, 127.01], [36.997, 127.01], [36.997, 127.0]]) },
    ] },
    { type: 'way', id: 2, tags: { waterway: 'river' }, geometry: ring([[37.0, 126.995], [37.0, 127.015]]) },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ type: 'FeatureCollection', features: [] }) }));
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) }));
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const route = await page.evaluate(() => waterRoute({ lat: 37.0, lng: 126.996 }, { lat: 37.0, lng: 127.014 }));
  expect(route.err).toBeUndefined();
  expect(route.coords.length).toBeGreaterThan(2);
  for (let i = 1; i < route.coords.length; i++) {
    const a = route.coords[i - 1], b = route.coords[i];
    for (let step = 0; step <= 30; step++) {
      const t = step / 30, lat = a[0] + (b[0] - a[0]) * t, lon = a[1] + (b[1] - a[1]) * t;
      expect(lat > 36.997 && lat < 37.003 && lon > 127.0 && lon < 127.01).toBe(false);
    }
  }
  await context.close();
  await browser.close();
});

test('a land waypoint can continue to another water route', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const page = await browser.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(async () => {
    const original = waterRoute;
    let calls = 0;
    try {
      waterRoute = async () => { calls++; return { coords: [[37, 127.003], [37, 127.01]], km: 1, access: [[[37, 127.002], [37, 127.003]]] }; };
      measPts = [L.latLng(37, 127), L.latLng(37, 127.002)];
      measSegs = [{ coords: [[37, 127], [37, 127.001]], km: 0.1, access: [[[37, 127.001], [37, 127.002]]] }];
      _measQueue = [{ pt: L.latLng(37, 127.01), mode: 'water' }];
      await _runMeasQueue();
      const afterDryEnd = { points: measPts.length, segments: measSegs.length, calls };
      measPts = [L.latLng(37, 127), L.latLng(37, 127.002)];
      measSegs = [{ coords: [[37, 127], [37, 127.002]], km: 0.2, access: [] }];
      _measQueue = [{ pt: L.latLng(37, 127.01), mode: 'water' }];
      await _runMeasQueue();
      return { afterDryEnd, afterDryStart: { points: measPts.length, segments: measSegs.length, calls } };
    } finally { waterRoute = original; }
  });
  expect(result.afterDryEnd).toEqual({ points: 3, segments: 2, calls: 1 });
  expect(result.afterDryStart).toEqual({ points: 3, segments: 2, calls: 2 });
  await browser.close();
});

test('waterway calculation overlaps river loading and shares simultaneous Overpass requests', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const page = await browser.newPage();
  await page.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof waterRoute === 'function');
  const result = await page.evaluate(async () => {
    let releaseRivers, overpassStarted = false, mirrorRequests = 0;
    const originalStatic = staticWaterRoute, originalFetch = overpassFetch, originalOne = overpassOne;
    try {
      window.staticWaterRoute = () => new Promise(resolve => { releaseRivers = () => resolve(null); });
      window.overpassFetch = async () => { overpassStarted = true; return null; };
      const route = waterRoute({ lat: 37, lng: 127 }, { lat: 37.001, lng: 127.001 });
      for(let i=0;i<30&&!overpassStarted;i++)await new Promise(resolve => setTimeout(resolve,10));
      const overlapped = overpassStarted && typeof releaseRivers === 'function';
      releaseRivers();
      await route;
      window.overpassFetch = originalFetch;
      window.overpassOne = async () => {
        mirrorRequests++;
        await new Promise(resolve => setTimeout(resolve, 40));
        return { elements: [{ type: 'way', tags: { waterway: 'river' }, geometry: [
          { lat: 37, lon: 127 }, { lat: 37.001, lon: 127.001 },
        ] }] };
      };
      await Promise.all([overpassFetch('dedupe-test'), overpassFetch('dedupe-test')]);
      return { overlapped, mirrorRequests };
    } finally {
      window.staticWaterRoute = originalStatic;
      window.overpassFetch = originalFetch;
      window.overpassOne = originalOne;
    }
  });
  expect(result.overlapped).toBe(true);
  expect(result.mirrorRequests).toBe(4);
  await browser.close();
});

test('dynamic waterway simplification does not cut across a narrow peninsula', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const overpass = { elements: [
    { type: 'relation', id: 10, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[37.004, 127.003], [37.016, 127.003], [37.016, 127.013], [37.004, 127.013], [37.004, 127.003]]) },
      { role: 'inner', geometry: ring([[37.0085, 127.007], [37.0115, 127.007], [37.0115, 127.009], [37.0085, 127.009], [37.0085, 127.007]]) },
    ] },
    { type: 'way', id: 11, tags: { waterway: 'river', name: '테스트강' }, geometry: ring([
      [37.01, 127.006], [37.0122, 127.0068], [37.0124, 127.0092], [37.01, 127.01],
    ]) },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ type: 'FeatureCollection', features: [] }) });
  });
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) });
  });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const result = await page.evaluate(async () => {
    const route = await waterRoute({ lat: 37.01, lng: 127.006 }, { lat: 37.01, lng: 127.01 });
    let crossesLand = false;
    for (let i = 1; i < route.coords.length; i++) for (let step = 0; step <= 40; step++) {
      const t = step / 40, a = route.coords[i - 1], b = route.coords[i];
      const p = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
      if (p[0] > 37.0085 && p[0] < 37.0115 && p[1] > 127.007 && p[1] < 127.009) crossesLand = true;
    }
    return { coords: route.coords, crossesLand };
  });
  expect(result.crossesLand).toBe(false);
  expect(result.coords.some((p) => p[0] > 37.0115)).toBe(true);
  await context.close();
  await browser.close();
});

test('Chuncheonho route follows the mapped waterway into Owol-ri without a land shortcut', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  await context.route(/\/owol_waterways_v2\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const rivers = { type: 'FeatureCollection', features: [{
    type: 'Feature', properties: { name: '북한강', kind: 'river' },
    geometry: { type: 'LineString', coordinates: [[127.654, 37.978], [127.654, 37.987]] },
  }] };
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const overpass = { elements: [
    {
      type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[37.979, 127.643], [37.987, 127.643], [37.987, 127.655], [37.979, 127.655], [37.979, 127.643]]) },
      ],
    },
    {
      type: 'way', id: 2, tags: { waterway: 'river', name: '북한강' },
      geometry: ring([[37.986, 127.654], [37.9833, 127.6568]]),
    },
    {
      type: 'way', id: 3, tags: { waterway: 'river', name: '북한강' },
      geometry: ring([
        [37.9833, 127.6568], [37.9796, 127.6519], [37.9788, 127.6491],
        [37.9802, 127.6475], [37.98337, 127.64599], [37.983002, 127.644284],
      ]),
    },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(rivers) });
  });
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) });
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof waterRoute === 'function');
  const result = await page.evaluate(() => waterRoute({ lat: 37.986, lng: 127.654 }, { lat: 37.983002, lng: 127.644284 }));
  expect(result.access).toEqual([]);
  expect(result.coords[result.coords.length - 1]).toEqual([37.983002, 127.644284]);
  expect(result.coords.some((p) => p[0] < 37.98 && p[1] < 127.652)).toBe(true);
  expect(result.coords.some((p) => p[1] > 127.656)).toBe(true);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('Owol bridge channel connects to the middle of the North Han River way', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  await context.route(/\/owol_waterways_v2\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const overpass = { elements: [
    { type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[37.973, 127.64], [37.989, 127.64], [37.989, 127.665], [37.973, 127.665], [37.973, 127.64]]) },
    ] },
    { type: 'way', id: 26084529, tags: { waterway: 'river', name: '북한강' }, geometry: ring([
      [37.9836299, 127.6548804], [37.9825258, 127.6618407],
    ]) },
    { type: 'way', id: 931930968, tags: { waterway: 'river', name: '북한강' }, geometry: ring([
      [37.983002, 127.644284], [37.9785, 127.646], [37.978, 127.651], [37.9833309, 127.6567653],
    ]) },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ type: 'FeatureCollection', features: [] }) }));
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, (route) => route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) }));
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const route = await page.evaluate(() => waterRoute({ lat: 37.983002, lng: 127.644284 }, { lat: 37.9827, lng: 127.6607 }));
  expect(route.err).toBeUndefined();
  expect(route.access).toEqual([]);
  expect(route.coords.some((p) => p[0] < 37.98)).toBe(true);
  expect(route.km).toBeGreaterThan(2);
  await context.close();
  await browser.close();
});

test('water route reaches a cove endpoint by following the water surface around land', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const land = [37.006, 127.003, 37.017, 127.008];
  const overpass = { elements: [
    { type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[36.995, 126.995], [37.02, 126.995], [37.02, 127.015], [36.995, 127.015], [36.995, 126.995]]) },
      { role: 'inner', geometry: ring([[land[0], land[1]], [land[2], land[1]], [land[2], land[3]], [land[0], land[3]], [land[0], land[1]]]) },
    ] },
    { type: 'way', id: 2, tags: { waterway: 'river', name: '테스트강' }, geometry: ring([[36.998, 127.01], [37.018, 127.01]]) },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ type: 'FeatureCollection', features: [] }) });
  });
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) });
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof waterRoute === 'function');
  const result = await page.evaluate(async ({ land }) => {
    const route = await waterRoute({ lat: 37.015, lng: 127.01 }, { lat: 37.012, lng: 127.0 });
    let crossesLand = false;
    for (let i = 1; i < route.coords.length; i++) {
      const a = route.coords[i - 1], b = route.coords[i];
      for (let step = 0; step <= 40; step++) {
        const t = step / 40, p = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
        if (p[0] > land[0] && p[0] < land[2] && p[1] > land[1] && p[1] < land[3]) crossesLand = true;
      }
    }
    return { route, crossesLand };
  }, { land });
  expect(result.route.access).toEqual([]);
  expect(result.route.coords[result.route.coords.length - 1]).toEqual([37.012, 127.0]);
  expect(result.route.coords.some((p) => p[0] < land[0] || p[0] > land[2])).toBe(true);
  expect(result.crossesLand).toBe(false);
  const shore = await page.evaluate(() => waterRoute(
    { lat: 37.015, lng: 127.01 },
    { lat: 37.012, lng: 127.007 },
  ));
  expect(shore.err).toBeUndefined();
  expect(shore.coords[shore.coords.length - 1]).toEqual([37.012, 127.007]);
  expect(shore.access).toHaveLength(1);
  expect(shore.access[0][0][1]).toBeGreaterThan(127.008);
  expect(shore.access[0][0][1]).toBeLessThan(127.0085);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('water route enters the nearest edge projection without an endpoint backtrack', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const overpass = { elements: [
    { type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[36.997, 126.975], [37.003, 126.975], [37.003, 127.025], [36.997, 127.025], [36.997, 126.975]]) },
    ] },
    { type: 'way', id: 2, tags: { waterway: 'river', name: '투영강' }, geometry: ring([[37.0, 127.02], [37.0, 127.0], [37.0, 126.98]]) },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ type: 'FeatureCollection', features: [] }) });
  });
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) });
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof waterRoute === 'function');
  const result = await page.evaluate(() => waterRoute({ lat: 36.999, lng: 127.014 }, { lat: 37.0, lng: 126.98 }));
  expect(result.access).toEqual([]);
  expect(result.coords.length).toBeGreaterThanOrEqual(2);
  expect(result.coords[0]).toEqual([36.999, 127.014]);
  expect(result.coords[result.coords.length - 1]).toEqual([37.0, 126.98]);
  expect(Math.max(...result.coords.slice(1).map((p) => p[1]))).toBeLessThan(127.015);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('land destination connects from the nearest shoreline to the selected point', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.route(/\/water_tiles\/manifest\.json(?:\?|$)/, (route) => route.fulfill({ status: 404, body: 'not found' }));
  const ring = (points) => points.map(([lat, lon]) => ({ lat, lon }));
  const rivers = { type: 'FeatureCollection', features: [{
    type: 'Feature', properties: { name: '테스트강', kind: 'river' },
    geometry: { type: 'LineString', coordinates: [[127.0, 37.01], [127.0, 36.99]] },
  }] };
  const overpass = { elements: [
    { type: 'relation', id: 1, tags: { natural: 'water' }, members: [
      { role: 'outer', geometry: ring([[36.988, 126.998], [37.012, 126.998], [37.012, 127.001], [36.988, 127.001], [36.988, 126.998]]) },
    ] },
    { type: 'way', id: 2, tags: { waterway: 'river', name: '테스트강' }, geometry: ring([[37.01, 127.0], [36.99, 127.0], [36.972, 127.0]]) },
  ] };
  await context.route(/\/rivers\.geojson(?:\?|$)/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(rivers) });
  });
  await context.route(/https:\/\/[^/]*overpass[^/]*\/api\/interpreter/, async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify(overpass) });
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof waterRoute === 'function');
  const result = await page.evaluate(() => waterRoute(
    { lat: 37.008, lng: 127.0 },
    { lat: 36.992, lng: 127.0045 },
  ));
  expect(result.access).toHaveLength(1);
  expect(result.coords[0]).toEqual([37.008, 127.0]);
  expect(result.coords[result.coords.length - 1]).toEqual([36.992, 127.0045]);
  expect(result.access[0][0][0]).toBeCloseTo(36.992, 3);
  expect(result.access[0][0][1]).toBeGreaterThan(127.0008);
  expect(result.access[0][0][1]).toBeLessThan(127.001);
  expect(result.km).toBeGreaterThan(1.8);
  await page.evaluate(() => {
    startMeasure();
    _measPickPoint({ lat: 37.008, lng: 127.0 }, '출발');
    _measPickPoint({ lat: 36.992, lng: 127.0045 }, '육지 랜딩');
  });
  await page.waitForFunction(() => measPts.length === 2 && !_measRunning);
  const selected = await page.evaluate(() => ({
    end: [measPts[1].lat, measPts[1].lng],
    label: measPts[1]._measLabel,
    routeEnd: measSegs[0].coords[measSegs[0].coords.length - 1],
  }));
  expect(selected.end).toEqual(selected.routeEnd);
  expect(selected.label).toBe('육지 랜딩');
  const inland = await page.evaluate(() => waterRoute(
    { lat: 37.008, lng: 127.0 },
    { lat: 36.992, lng: 127.03 },
  ));
  expect(inland.err).toBeUndefined();
  expect(inland.coords[inland.coords.length - 1]).toEqual([36.992, 127.03]);
  expect(inland.access[inland.access.length - 1][1]).toEqual([36.992, 127.03]);
  await page.evaluate(() => _measPickPoint({ lat: 37.0, lng: 127.0 }, '다음 지점'));
  await page.waitForFunction(() => measPts.length === 3 && !_measRunning);
  const continued = await page.evaluate(() => ({
    start: measSegs[1].coords[0],
    end: measSegs[1].coords[measSegs[1].coords.length - 1],
  }));
  expect(continued.start).toEqual([36.992, 127.0045]);
  expect(continued.end).toEqual([37.0, 127.0]);
  await page.evaluate(() => finishMeasure());
  const saved = await page.evaluate(() => _lastMeasureShare);
  expect(saved.coords).toContainEqual([36.992, 127.0045]);
  expect(saved.coords[saved.coords.length - 1]).toEqual([37.0, 127.0]);
  const newerWaterline = await page.evaluate(() => waterRoute(
    { lat: 37.008, lng: 127.0 },
    { lat: 36.985, lng: 127.001 },
  ));
  expect(newerWaterline.err).toBeUndefined();
  expect(newerWaterline.coords[newerWaterline.coords.length - 1]).toEqual([36.985, 127.001]);
  expect(newerWaterline.access).toHaveLength(1);
  expect(newerWaterline.access[0][0][0]).toBeCloseTo(36.985, 3);
  expect(newerWaterline.access[0][0][1]).toBeCloseTo(127.0, 3);
  // 수면 다각형이 끊긴 곳도 확인된 하천 중심선이 이어지면 계산을 포기하지 않는다.
  const beyondPolygon = await page.evaluate(() => waterRoute(
    { lat: 37.008, lng: 127.0 },
    { lat: 36.972, lng: 127.001 },
  ));
  expect(beyondPolygon.err).toBeUndefined();
  expect(beyondPolygon.access).toHaveLength(1);
  expect(beyondPolygon.coords[beyondPolygon.coords.length - 1]).toEqual([36.972, 127.001]);
  expect(beyondPolygon.access[0][0][0]).toBeCloseTo(36.972, 3);
  expect(beyondPolygon.access[0][0][1]).toBeCloseTo(127.0, 3);
  expect(beyondPolygon.km).toBeGreaterThan(3);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('campsites are visible only while administrator mode is active', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 1200, height: 800 } });
  await context.addInitScript(() => localStorage.setItem('mc_admin', 'test-admin-key'));
  const campsite = { id: 'camp-test', lat: 36.3, lng: 127.8, type: '캠핑사이트', name: '관리자 캠프 🔒 관리자 전용', note: '관리자 전용', t: 1 };
  const publicFood = { id: 'food-test', lat: 36.301, lng: 127.801, type: '식당/카페', name: '공개 식당', note: '', t: 1 };
  let savedCampsite = null;
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/admincheck')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true }) });
    } else if (url.pathname.endsWith('/obstacles')) {
      const body = route.request().method() === 'POST' ? route.request().postDataJSON() : null;
      expect(body === null || body.action === 'list-admin').toBe(true);
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([publicFood, campsite]) });
    } else if (url.pathname.endsWith('/obstacle') && route.request().method() === 'POST') {
      savedCampsite = route.request().postDataJSON();
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, obstacle: { id: 'camp-new', lat: 36.3, lng: 127.8, type: savedCampsite.type, name: savedCampsite.name, note: savedCampsite.note, t: 2 } }) });
    } else if (url.pathname.endsWith('/launch-sites')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], truncated: false }) });
    } else if (url.pathname.endsWith('/admin-sheet-link')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, url: '' }) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => isAdmin() && !!_obstacles['camp-test']);
  await page.evaluate(() => hideGate());
  await page.evaluate(() => map.setView([36.3, 127.8], 14, { animate: false }));
  await expect(page.locator('.obs-camp')).toHaveCount(1);
  await expect(page.locator('.obs-camp')).toHaveText('🏕️🔒');
  await page.locator('.obs-camp').hover({ timeout: 3000 });
  await expect(page.getByRole('tooltip', { name: '관리자 캠프 🔒 관리자 전용' })).toBeVisible({ timeout: 3000 });
  expect(await page.evaluate(() => _localSearch('관리자 캠프').some((item) => item.o?.id === 'camp-test'))).toBe(true);

  await page.evaluate(() => openObsModal('add', { lat: 36.3, lng: 127.8 }));
  const typeButtons = page.locator('#obBody .seg-b[data-ty]');
  await expect(typeButtons).toHaveCount(12);
  for (let i = 0; i < await typeButtons.count(); i++) {
    await typeButtons.nth(i).click({ timeout: 3000 });
    await expect(page.locator('#obNameRow')).toBeVisible({ timeout: 3000 });
  }
  const campsiteButton = page.locator('#obBody .seg-b[data-ty="캠핑사이트"]');
  await expect(campsiteButton).toBeVisible();
  expect(await campsiteButton.evaluate((node) => getComputedStyle(node).gridColumnStart)).toBe('2');
  await campsiteButton.click();
  await expect(campsiteButton).toHaveClass(/on/);
  await expect(page.locator('#obNameRow')).toBeVisible();
  await expect(page.locator('#obNameRow .sg-label')).toHaveText('제목 (선택)');
  await page.locator('#obName').fill('새 캠핑사이트');
  await page.locator('#obSave').click();
  await expect(page.locator('#obsModal')).not.toHaveClass(/open/);
  expect(savedCampsite.type).toBe('캠핑사이트');
  expect(savedCampsite.name).toBe('새 캠핑사이트');
  await expect(page.locator('.obs-camp')).toHaveCount(2);

  await page.evaluate(() => _setAdmin(false));
  await page.waitForFunction(() => !_obstacles['camp-test']);
  await expect(page.locator('.obs-camp')).toHaveCount(0);
  expect(await page.evaluate(() => _localSearch('관리자 캠프').length)).toBe(0);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('obstacles use icon-only markers with hover names except famous places', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 1200, height: 800 } });
  const obstacles = [
    { id: 'food-icon', lat: 36.3, lng: 127.8, type: '식당/카페', name: '강변 식당', note: '' },
    { id: 'rapid-icon', lat: 36.31, lng: 127.81, type: '여울', name: '돌개 여울', note: '' },
    { id: 'pass-icon', lat: 36.315, lng: 127.815, type: '통과지점', name: '수로 입구', note: '우측 통과' },
    { id: 'spot-label', lat: 36.32, lng: 127.82, type: '유명지', name: '절벽 전망대', note: '' },
  ];
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/obstacles')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(obstacles) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => !!_obstacles['food-icon'] && !!_obstacles['spot-label']);
  await page.evaluate(() => hideGate());
  await page.evaluate(() => map.setView([36.31, 127.81], 14, { animate: false }));
  await expect(page.locator('.obs-food')).toHaveText('🍽️');
  await expect(page.locator('.obs-yeoul')).toHaveText('🌊');
  await expect(page.locator('.obs-food')).toHaveClass(/obs-icon-only/);
  await expect(page.locator('.obs-yeoul')).toHaveClass(/obs-icon-only/);
  await expect(page.locator('.obs-pass')).toHaveText('↓');
  await expect(page.locator('.obs-pass')).toHaveClass(/obs-icon-only/);
  await expect(page.locator('.obs-spot')).toHaveText('⭐ 절벽 전망대');
  await expect(page.locator('.obs-spot')).not.toHaveClass(/obs-icon-only/);
  await page.locator('.obs-food').hover({ timeout: 3000 });
  await expect(page.getByRole('tooltip', { name: '강변 식당' })).toBeVisible({ timeout: 3000 });
  await page.locator('.obs-yeoul').hover({ timeout: 3000 });
  await expect(page.getByRole('tooltip', { name: '돌개 여울' })).toBeVisible({ timeout: 3000 });
  await page.locator('.obs-pass').click();
  await expect(page.locator('.leaflet-popup-content')).toContainText('수로 입구');
  await expect(page.locator('.leaflet-popup-content')).toContainText('우측 통과');
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('passage marker details open for a non-admin mobile viewer', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/obstacles')) {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([
        { id: 'pass-mobile', lat: 36.31, lng: 127.81, type: '통과지점', name: '수로 입구', note: '우측 통과' },
      ]) });
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
  });
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => !!_obstacles['pass-mobile']);
  await page.evaluate(() => hideGate());
  await page.evaluate(() => map.setView([36.31, 127.81], 14, { animate: false }));
  await expect(page.locator('.obs-pass')).toBeVisible();
  await page.locator('.obs-pass').click();
  await expect(page.locator('.leaflet-popup-content')).toContainText('수로 입구');
  await expect(page.locator('.leaflet-popup-content')).toContainText('우측 통과');
  await context.close();
  await browser.close();
});

test('plain refresh restores map center and zoom while share URLs take priority', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined');
  await page.evaluate(() => map.setView([37.123456, 128.54321], 14, { animate: false }));
  await page.waitForFunction(() => JSON.parse(localStorage.getItem('mc_map_view_v1') || 'null')?.zoom === 14);

  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined');
  const restored = await page.evaluate(() => ({ center: map.getCenter(), zoom: map.getZoom() }));
  expect(restored.zoom).toBe(14);
  // Leaflet rounds a restored center to the nearest mobile viewport pixel (about 2 m at z14).
  expect(Math.abs(restored.center.lat - 37.123456)).toBeLessThan(0.00003);
  expect(Math.abs(restored.center.lng - 128.54321)).toBeLessThan(0.00003);

  await page.goto(baseURL + '/?course=1', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined');
  expect(await page.evaluate(() => _initialMapView)).toBeNull();
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('historical imagery opens from the satellite legend row at the current map center', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const redPng = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGO8o6HBwMDAxAAGAA7uATD++YiCAAAAAElFTkSuQmCC', 'base64');
  const bluePng = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGPUCLjDwMDAxAAGAA9mAVi5O1urAAAAAElFTkSuQmCC', 'base64');
  await context.route('https://server.arcgisonline.com/**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'image/png', headers: { 'Access-Control-Allow-Origin': '*' }, body: redPng });
  });
  await context.route('https://wayback.maptiles.arcgis.com/**', async (route) => {
    if (route.request().url().includes('GetCapabilities')) {
      const xml = '<?xml version="1.0"?><Capabilities><Contents>'
        + '<Layer><Title>Wayback 2024-02-01</Title><ResourceURL template="https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/123/{TileMatrix}/{TileRow}/{TileCol}"/></Layer>'
        + '<Layer><Title>Wayback 2023-01-01</Title><ResourceURL template="https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/456/{TileMatrix}/{TileRow}/{TileCol}"/></Layer>'
        + '</Contents></Capabilities>';
      await route.fulfill({ status: 200, contentType: 'application/xml', headers: { 'Access-Control-Allow-Origin': '*' }, body: xml });
    } else {
      const png = route.request().url().includes('/tile/123/') ? redPng : bluePng;
      await route.fulfill({ status: 200, contentType: 'image/png', headers: { 'Access-Control-Allow-Origin': '*' }, body: png });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof map !== 'undefined' && !!document.querySelector('.wayback-open'));
  await page.evaluate(() => {
    document.getElementById('gate').style.display = 'none';
    map.setView([37.1234, 127.5678], 12, { animate: false });
    document.querySelector('.leaflet-control-layers').classList.remove('lc-collapsed');
  });

  const button = page.locator('.sat-base-row .wayback-open');
  await expect(button).toHaveText('🕘 과거');
  const baseRowLayout = await page.evaluate(() => {
    const rows = Array.from(document.querySelectorAll('.leaflet-control-layers-base>label'));
    return {
      heights: rows.map((row) => row.getBoundingClientRect().height),
      centerOffsets: rows.map((row) => {
        const rr = row.getBoundingClientRect();
        const input = row.querySelector('input').getBoundingClientRect();
        return Math.abs((input.top + input.height / 2) - (rr.top + rr.height / 2));
      }),
      buttonHeight: document.querySelector('.wayback-open').getBoundingClientRect().height,
    };
  });
  expect(baseRowLayout.heights).toHaveLength(3);
  expect(Math.max(...baseRowLayout.heights) - Math.min(...baseRowLayout.heights)).toBeLessThanOrEqual(0.5);
  expect(Math.max(...baseRowLayout.centerOffsets)).toBeLessThanOrEqual(0.5);
  expect(baseRowLayout.buttonHeight).toBe(26);
  // Leaflet의 모바일 레이어 컨트롤은 접힌 상태에서 합성 클릭을 삼킬 수 있어 DOM 클릭으로 실제 핸들러를 검증한다.
  await page.evaluate(() => document.querySelector('.sat-base-row .wayback-open').click());
  await page.waitForFunction(() => !!_wbTarget && document.getElementById('waybackCtl').classList.contains('on'), null, { timeout: 5000 });
  const opened = await page.evaluate(() => ({
    lat: _wbTarget.lat,
    lng: _wbTarget.lng,
    label: document.getElementById('waybackName').textContent,
    satellite: map.hasLayer(baseSat),
    savedBase: localStorage.getItem('mc_basemap'),
    damStillHasButton: _damPopupHtml(DAMS[0], null).includes('과거 위성사진 보기'),
  }));
  expect(Math.abs(opened.lat - 37.1234)).toBeLessThan(0.0001);
  expect(Math.abs(opened.lng - 127.5678)).toBeLessThan(0.0001);
  expect(opened.label).toBe('현재 지도 중심 주변');
  expect(opened.satellite).toBe(true);
  expect(opened.savedBase).toBe('위성지도');
  expect(opened.damStillHasButton).toBe(false);
  await expect(page.locator('#waybackDate')).toBeEnabled({ timeout: 5000 });
  await expect(page.locator('#waybackDate')).toHaveValue('456');
  await expect(page.locator('#waybackDate option')).toHaveText('2023-01-01 배포 · 변화 확인');
  await expect(page.locator('#waybackNote')).toContainText('현재 화면 5개 지점');
  await expect(page.locator('#waybackNote')).toContainText('촬영일이 아닌 ESRI 배포일');
  const fullMode = await page.evaluate(() => ({
    mode: _wbMode,
    bounded: !!_wbLayer.options.bounds,
    clip: _wbLayer.getContainer().style.clip,
    compareSplit: document.getElementById('waybackCompare').classList.contains('split'),
  }));
  expect(fullMode).toEqual({ mode: 'full', bounded: false, clip: '', compareSplit: false });

  // 과거 영상을 연 지점에서 멀리 이동해도 같은 배포본 레이어가 계속 유지되어야 한다.
  await page.evaluate(() => { map.setView([35.18, 129.08], 12, { animate: false }); });
  await page.waitForTimeout(100);
  const afterMove = await page.evaluate(() => ({
    center: map.getCenter(),
    active: map.hasLayer(_wbLayer),
    version: _wbLayer._url.includes('/tile/456/'),
    bounded: !!_wbLayer.options.bounds,
  }));
  expect(afterMove.active).toBe(true);
  expect(afterMove.version).toBe(true);
  expect(afterMove.bounded).toBe(false);
  expect(Math.abs(afterMove.center.lat - 35.18)).toBeLessThan(0.01);

  await page.evaluate(() => document.querySelector('#waybackMode [data-mode="split"]').click());
  const splitMode = await page.evaluate(() => ({
    mode: _wbMode,
    clip: _wbLayer.getContainer().style.clip,
    compareSplit: document.getElementById('waybackCompare').classList.contains('split'),
  }));
  expect(splitMode.mode).toBe('split');
  expect(splitMode.clip).toContain('rect(');
  expect(splitMode.compareSplit).toBe(true);
  const pixelThresholds = await page.evaluate(() => {
    const pixels = (count, diff, changed) => {
      const a = new Uint8ClampedArray(count * 4);
      const b = new Uint8ClampedArray(count * 4);
      for (let i = 0; i < count; i++) { a[i * 4 + 3] = 255; b[i * 4 + 3] = 255; }
      for (let i = 0; i < changed; i++) b[i * 4] = diff;
      return _wbPixelsMeaningful(a, b);
    };
    const snapshots = (changed) => {
      const a = Array.from({ length: 5 }, () => new Uint8ClampedArray(4000));
      const b = Array.from({ length: 5 }, () => new Uint8ClampedArray(4000));
      for (let i = 0; i < changed; i++) b[0][i * 4] = 15;
      return _wbSnapshotMeaningful(a, b);
    };
    return {
      identical: pixels(1000, 0, 0), tiny: pixels(1000, 15, 2),
      high: pixels(1000, 25, 5), medium: pixels(1000, 15, 100),
      oneTileMinor: snapshots(50), oneTileClear: snapshots(500),
    };
  });
  expect(pixelThresholds).toEqual({ identical: false, tiny: false, high: true, medium: true, oneTileMinor: false, oneTileClear: true });

  await page.evaluate(() => document.getElementById('waybackClose').click());
  await page.waitForFunction(() => _wbTarget === null, null, { timeout: 5000 });
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('course name suggestion omits province and starts at city or county', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof _shortCoursePlace === 'function');
  const names = await page.evaluate(() => ({
    chuncheon: _shortCoursePlace('', '강원특별자치도 춘천시 신북읍 신포리 1'),
    gokseong: _shortCoursePlace('', '전라남도 곡성군 석곡면 공북리 2'),
    suwon: _shortCoursePlace('', '경기도 수원시 영통구 이의동 3'),
    seoul: _shortCoursePlace('', '서울특별시 강남구 청담동 4'),
    labelled: _shortCoursePlace('강원특별자치도 춘천시 - 신포리(신북읍)', ''),
    labelledAddress: _shortCoursePlace('화천군 - 강원특별자치도 화천군 간동면 구만리 1395-1', ''),
    prefixedAddress: _shortCoursePlace('화천군 강원특별자치도 화천군 간동면 구만리 1393', ''),
    shortNamedPlace: _shortCoursePlace('춘천 오월리', ''),
  }));
  expect(names).toEqual({
    chuncheon: '춘천시 신북읍 신포리 1',
    gokseong: '곡성군 석곡면 공북리 2',
    suwon: '수원시 영통구 이의동 3',
    seoul: '서울특별시 강남구 청담동 4',
    labelled: '춘천시 신포리(신북읍)',
    labelledAddress: '화천군 간동면 구만리 1395-1',
    prefixedAddress: '화천군 간동면 구만리 1393',
    shortNamedPlace: '춘천 오월리',
  });
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('duplicate geocoder place names show reverse-geocoded region hints', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const places = [
    { point: { x: '126.70000', y: '37.80000' }, title: '<b>와룡산</b>', address: {} },
    { point: { x: '128.10000', y: '35.10000' }, title: '<b>와룡산</b>', address: {} },
    { point: { x: '128.70000', y: '35.20000' }, title: '<b>와룡산</b>', address: {} },
  ];
  const addressByPoint = {
    '126.7,37.8': '경기도 고양시 덕양구 용두동',
    '128.1,35.1': '경상남도 사천시 백천동 60-1',
    '128.7,35.2': '경상남도 창원시 진해구 자은동',
  };
  await context.route('https://api.vworld.kr/**', async (route) => {
    const url = new URL(route.request().url()), callback = url.searchParams.get('callback');
    let data;
    if (url.pathname === '/req/search') {
      data = url.searchParams.get('type') === 'place'
        ? { response: { status: 'OK', result: { items: places } } }
        : { response: { status: 'NOT_FOUND' } };
    } else {
      const address = addressByPoint[url.searchParams.get('point')] || '';
      data = { response: { status: 'OK', result: address ? [{ type: 'parcel', text: address }] : [] } };
    }
    await route.fulfill({ status: 200, contentType: 'application/javascript', body: `${callback}(${JSON.stringify(data)})` });
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.evaluate(() => hideGate());
  await page.locator('#srchQ').fill('와룡산');
  await page.locator('#srchForm button').click();
  await expect(page.locator('.sr-item')).toHaveCount(3);
  await expect(page.locator('.sr-sub')).toHaveCount(3);
  const hints = await page.locator('.sr-sub').allTextContents();
  expect(hints).toEqual([
    '경기도 고양시 덕양구 용두동',
    '경상남도 사천시 백천동 60-1',
    '경상남도 창원시 진해구 자은동',
  ]);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('major Korean lakes and regional aliases are available in local search', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const found = await page.evaluate(() => {
    const names = ['파로호', '소양호', '충주호', '제천호', '담양호'];
    return Object.fromEntries(names.map((name) => {
      const row = _localSearch(name).find((item) => item.kind === 'lake');
      return [name, row && { label: row.label, sub: row.sub, bounds: row.lake.bounds }];
    }));
  });
  expect(found['파로호'].label).toBe('🏞️ 파로호');
  expect(found['소양호'].sub).toContain('춘천시·인제군·양구군');
  expect(found['충주호'].sub).toContain('충주시·제천시·단양군');
  expect(found['제천호'].label).toBe('🏞️ 청풍호');
  expect(found['제천호'].sub).toContain('제천호로도 검색됨');
  expect(found['담양호'].sub).toContain('전라남도 담양군');
  expect(found['파로호'].bounds).toHaveLength(2);
  expect(errors).toEqual([]);
  await browser.close();
});

test('entered places and courses stay above public map indexes in search preview', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const order = await page.evaluate(() => {
    const previous = _kvPlaces;
    _kvPlaces = [{ id: 'priority-test', name: '파로호 선착장', cat: '런칭', lat: 38.1, lng: 127.8 }];
    const rows = _orderedLocalSearch('파로호',
      [{ kind: 'river', label: '🌊 파로호 유입하천' }],
      [{ kind: 'road', label: '🛣️ 파로호길' }]);
    _kvPlaces = previous;
    return rows.map((row) => row.kind);
  });
  expect(order).toEqual(['kvplace', 'lake', 'river', 'road']);
  await browser.close();
});

test('water level controls stay aligned and readable in the mobile legend', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.evaluate(() => hideGate());
  await page.locator('.lc-title').click();
  const mobileSheet = await page.locator('.leaflet-control-layers').evaluate((panel) => {
    const box = panel.getBoundingClientRect();
    return {
      left: box.left,
      right: box.right,
      bottom: box.bottom,
      width: box.width,
      viewportWidth: innerWidth,
      viewportHeight: innerHeight,
      horizontalOverflow: panel.scrollWidth > panel.clientWidth + 1,
    };
  });
  expect(mobileSheet.left).toBeGreaterThanOrEqual(11);
  expect(mobileSheet.right).toBeLessThanOrEqual(mobileSheet.viewportWidth - 11);
  expect(mobileSheet.width).toBeGreaterThanOrEqual(mobileSheet.viewportWidth - 26);
  expect(mobileSheet.bottom).toBeLessThanOrEqual(mobileSheet.viewportHeight - 7);
  expect(mobileSheet.horizontalOverflow).toBe(false);
  await expect(page.locator('#hint')).toBeHidden();
  const items = page.locator('.lc-water-row label');
  await expect(items).toHaveCount(3);
  await expect(items).toHaveText([/하천/, /호수·댐/, /CCTV/]);
  const layout = await items.evaluateAll((nodes) => nodes.map((node) => {
    const box = node.getBoundingClientRect();
    return { top: Math.round(box.top), height: box.height, fits: node.scrollWidth <= node.clientWidth + 1 };
  }));
  expect(new Set(layout.map((item) => item.top)).size).toBe(1);
  expect(layout.every((item) => item.fits)).toBe(true);
  expect(Math.max(...layout.map((item) => item.height))).toBeLessThanOrEqual(26);
  const stores = page.locator('.lc-store-row label');
  await expect(stores).toHaveText([/다이소/, /하나로마트/]);
  const storeLayout = await stores.evaluateAll((nodes) => nodes.map((node) => ({
    top: Math.round(node.getBoundingClientRect().top),
    height: node.getBoundingClientRect().height,
    fits: node.scrollWidth <= node.clientWidth + 1,
  })));
  expect(new Set(storeLayout.map((item) => item.top)).size).toBe(1);
  expect(storeLayout.every((item) => item.fits)).toBe(true);
  expect(Math.max(...storeLayout.map((item) => item.height))).toBeLessThanOrEqual(26);
  await page.close();
  const shortPage = await browser.newPage({ viewport: { width: 900, height: 520 } });
  await shortPage.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await shortPage.evaluate(() => hideGate());
  await shortPage.locator('.lc-title').click();
  const shortViewportLayout = await shortPage.evaluate(() => {
    const panel = document.querySelector('.leaflet-control-layers');
    panel.scrollTop = panel.scrollHeight;
    const box = panel.getBoundingClientRect();
    const title = panel.querySelector('.lc-title').getBoundingClientRect();
    return {
      top: box.top,
      bottom: box.bottom,
      viewportHeight: innerHeight,
      clientHeight: panel.clientHeight,
      scrollHeight: panel.scrollHeight,
      titleVisible: title.top >= box.top && title.bottom <= box.bottom,
    };
  });
  expect(shortViewportLayout.top).toBeGreaterThanOrEqual(10);
  expect(shortViewportLayout.bottom).toBeLessThanOrEqual(shortViewportLayout.viewportHeight - 9);
  expect(shortViewportLayout.scrollHeight).toBeGreaterThan(shortViewportLayout.clientHeight);
  expect(shortViewportLayout.titleVisible).toBe(true);
  expect(shortViewportLayout.clientHeight).toBeLessThanOrEqual(480);
  await shortPage.close();
  await browser.close();
});

test('legend stays clear of account, admin, and tour controls on short screens', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const device of [
    { viewport: { width: 390, height: 520 }, isMobile: true, hasTouch: true },
    { viewport: { width: 574, height: 520 }, isMobile: false, hasTouch: false },
  ]) {
    const page = await browser.newPage(device);
    await page.goto(baseURL + '/?tour=1', { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => {
      hideGate();
      const admin = document.getElementById('adminActions');
      admin.style.display = 'flex';
      admin.querySelectorAll('a,button').forEach((item) => { item.style.display = 'flex'; });
    });
    const collapsed = await page.evaluate(() => {
      const legend = document.querySelector('.leaflet-control-layers').getBoundingClientRect();
      const tour = document.getElementById('tripbar').getBoundingClientRect();
      return { legendBottom: legend.bottom, tourTop: tour.top, closed: document.querySelector('.leaflet-control-layers').classList.contains('lc-collapsed') };
    });
    expect(collapsed.closed).toBe(true);
    expect(collapsed.legendBottom).toBeLessThanOrEqual(collapsed.tourTop - 8);
    await page.locator('.lc-title').click();
    const expanded = await page.evaluate(() => {
      const legend = document.querySelector('.leaflet-control-layers').getBoundingClientRect();
      const top = document.querySelector('.leaflet-top.leaflet-right').getBoundingClientRect();
      return { legendTop: legend.top, legendLeft: legend.left, legendRight: legend.right, topBottom: top.bottom, tourHidden: getComputedStyle(document.getElementById('tripbar')).visibility === 'hidden' };
    });
    expect(expanded.legendTop).toBeGreaterThanOrEqual(expanded.topBottom + 7);
    expect(expanded.legendLeft).toBeGreaterThanOrEqual(0);
    expect(expanded.legendRight).toBeLessThanOrEqual(device.viewport.width);
    expect(expanded.tourHidden).toBe(true);
    await page.keyboard.press('Escape');
    await expect(page.locator('.leaflet-control-layers')).toHaveClass(/lc-collapsed/);
    await page.close();
  }
  await browser.close();
});

test('naver cafe, open chat, and paddling school shortcuts share a row below the account control', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const { width, tour } of [{ width: 320, tour: false }, { width: 390, tour: false }, { width: 960, tour: false }, { width: 1024, tour: false }, { width: 1280, tour: false }, { width: 390, tour: true }]) {
    const page = await browser.newPage({ viewport: { width, height: 844 } });
    await page.goto(baseURL + (tour ? '/?tour=1' : '/'), { waitUntil: 'domcontentloaded' });
    const cafe = page.locator('#naverCafeLink');
    const chat = page.locator('#openChatLink');
    const school = page.locator('#paddlingSchoolCtl');
    await expect(cafe).toBeVisible();
    await expect(cafe).toHaveText(/네이버카페/);
    await expect(cafe).toHaveAttribute('href', 'https://cafe.naver.com/afloat');
    await expect(cafe).toHaveAttribute('target', '_blank');
    await expect(chat).toBeVisible();
    await expect(chat).toHaveText(/오픈채팅/);
    await expect(chat).toHaveAttribute('href', 'https://open.kakao.com/o/gcURegPi');
    await expect(chat).toHaveAttribute('target', '_blank');
    await expect(school).toBeVisible();
    await expect(school).toHaveText(/패들링 스쿨/);
    await expect(school).toHaveAttribute('href', '/paddling/');
    const bounds = await page.evaluate(() => {
      const cafe = document.getElementById('naverCafeLink').getBoundingClientRect();
      const chat = document.getElementById('openChatLink').getBoundingClientRect();
      const school = document.getElementById('paddlingSchoolCtl').getBoundingClientRect();
      const tour = document.getElementById('tourEntry').getBoundingClientRect();
      return { cafeLeft: cafe.left, cafeRight: cafe.right, cafeTop: cafe.top, chatLeft: chat.left, chatRight: chat.right, schoolLeft: school.left, chatTop: chat.top, schoolTop: school.top, schoolRight: school.right, schoolBottom: school.bottom, tourTop: tour.top };
    });
    expect(bounds.cafeLeft).toBeGreaterThanOrEqual(0);
    expect(bounds.cafeRight).toBeLessThan(bounds.chatLeft);
    expect(Math.abs(bounds.cafeTop - bounds.chatTop)).toBeLessThan(2);
    expect(bounds.chatLeft).toBeGreaterThanOrEqual(0);
    expect(bounds.chatRight).toBeLessThan(bounds.schoolLeft);
    expect(Math.abs(bounds.chatTop - bounds.schoolTop)).toBeLessThan(2);
    expect(bounds.schoolRight).toBeLessThanOrEqual(width);
    if (width >= 1024 && !tour) {
      expect(await page.locator('#pcTopbar #openChatCtl').count()).toBe(1);
      expect(await page.locator('#pcTopbar #authbox').count()).toBe(1);
      const topbar = await page.evaluate(() => ({
        navRight: document.querySelector('#pcTopbar .pc-nav').getBoundingClientRect().right,
        linksLeft: document.querySelector('#pcTopbar .pc-right').getBoundingClientRect().left,
        linksRight: document.querySelector('#pcTopbar .pc-right').getBoundingClientRect().right,
      }));
      expect(topbar.navRight).toBeLessThanOrEqual(topbar.linksLeft);
      expect(topbar.linksRight).toBeLessThanOrEqual(width);
    } else {
      expect(bounds.schoolBottom).toBeLessThan(bounds.tourTop);
      const order = await page.locator('.leaflet-top.leaflet-right > .leaflet-control').evaluateAll((nodes) => nodes.map((node) => node.id));
      expect(order.indexOf('authbox')).toBeLessThan(order.indexOf('openChatCtl'));
    }
    await page.close();
  }
  await browser.close();
});

test('admin badge sits after map controls without covering menus on desktop and mobile', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const { width, tour } of [{ width: 320, tour: false }, { width: 390, tour: false }, { width: 960, tour: false }, { width: 1280, tour: false }, { width: 390, tour: true }]) {
    const page = await browser.newPage({ viewport: { width, height: 844 }, isMobile: width < 500, hasTouch: width < 500 });
    await page.goto(baseURL + (tour ? '/?tour=1' : '/'), { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => { hideGate(); _adminBadge(true); });
    const bounds = await page.evaluate(() => {
      const badge = document.getElementById('adminBadge');
      const rect = badge.getBoundingClientRect();
      const siblings = [...badge.parentElement.children].filter((el) => el !== badge && getComputedStyle(el).display !== 'none');
      const lastControlBottom = Math.max(0, ...siblings.map((el) => el.getBoundingClientRect().bottom));
      const topbar = document.getElementById('pcTopbar').getBoundingClientRect();
      return { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom, lastControlBottom,
        topbarBottom: getComputedStyle(document.getElementById('pcTopbar')).display === 'none' ? 0 : topbar.bottom,
        insideMapControls: badge.parentElement.matches('#map .leaflet-top.leaflet-right') };
    });
    expect(bounds.insideMapControls).toBe(true);
    expect(bounds.left).toBeGreaterThanOrEqual(0);
    expect(bounds.right).toBeLessThanOrEqual(width);
    expect(bounds.top).toBeGreaterThanOrEqual(bounds.lastControlBottom);
    expect(bounds.top).toBeGreaterThanOrEqual(bounds.topbarBottom);
    expect(bounds.bottom).toBeLessThanOrEqual(844);
    await page.close();
  }
  await browser.close();
});

test('course share URL and preview image use the course-specific map card', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof _drawCoursePreview === 'function' && typeof courseShareUrl === 'function');
  const preview = await page.evaluate(() => {
    const course = {
      name: '북한강 종주 #1 - 화천 평화의댐 오토캠핑장 ~ 화천 파로호유원지 선착장',
      km: 22.86,
      color: '#d500f9',
      coords: [[38.20519, 127.850647], [38.158603, 127.862341], [38.102075, 127.865463], [38.096304, 127.776642]],
    };
    const image = _drawCoursePreview(course, []);
    let payload = null;
    Object.defineProperty(navigator, 'share', { configurable: true, value: (data) => { payload = data; return Promise.resolve(); } });
    const prepare = _prepareCoursePreview;
    _prepareCoursePreview = () => Promise.resolve(true);
    shareCourse('k1788763953491', course.name, course.km);
    _prepareCoursePreview = prepare;
    return { url: courseShareUrl('k1788763953491'), prefix: image.slice(0, 27), length: image.length, payload };
  });
  expect(preview.url).toMatch(/^https:\/\/mycanoe-map\.kohoon0140\.workers\.dev\/c\/k1788763953491\?v=map2-[a-z0-9]+$/);
  expect(preview.payload.url).toBe(preview.url);
  expect(preview.payload.title).toContain('북한강 종주 #1');
  expect(preview.payload.text).toContain('약 22.86km');
  expect(preview.payload.text).not.toContain('canoe.crowdbase.kr');
  expect(preview.prefix).toBe('data:image/jpeg;base64,/9j/');
  expect(preview.length).toBeGreaterThan(50000);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('short measure links load the stored path and legacy links still decode', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const path = '_p~iF~ps|U_ulLnnqC_mqNvxq`@';
  await context.route('https://mycanoe-map.kohoon0140.workers.dev/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/measure-share')) {
      if (route.request().method() === 'POST') {
        const body = route.request().postDataJSON();
        expect(body.path).toBe(path);
        expect(body.km).toBe(10.13);
        await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify({ ok: true, id: 'm0123456789abcdefabcd' }) });
      } else {
        expect(url.searchParams.get('id')).toBe('m0123456789abcdefabcd');
        await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify({ ok: true, path, km: 10.13 }) });
      }
    } else {
      await route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: '[]' });
    }
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto(baseURL + '/?measure=m0123456789abcdefabcd', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => document.querySelector('.leaflet-popup-content')?.textContent.includes('10.13km'));
  expect(await page.evaluate(() => measDone.getLayers().some((group) => group.getLayers
    && group.getLayers().some((layer) => layer instanceof L.Polyline)))).toBe(true);
  const prepared = await page.evaluate(async ({ encoded }) => {
    localStorage.setItem('mc_user', JSON.stringify({ uid: '123', tok: 'test-token' }));
    const data = { coords: _decMeasure(encoded), km: 10.13 };
    _lastMeasureShare = data;
    await _prepareMeasureShare(data);
    return _lastMeasureShortUrl;
  }, { encoded: path });
  expect(prepared).toBe(baseURL + '/?measure=m0123456789abcdefabcd');
  expect(errors).toEqual([]);

  await context.unroute('https://mycanoe-map.kohoon0140.workers.dev/**');
  await page.goto(baseURL + '/?measure=' + encodeURIComponent(path) + '&km=10.13', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => document.querySelector('.leaflet-popup-content')?.textContent.includes('10.13km'));
  expect(await page.evaluate(() => measDone.getLayers().some((group) => group.getLayers
    && group.getLayers().some((layer) => layer instanceof L.Polyline)))).toBe(true);
  expect(errors).toEqual([]);
  await context.close();
  await browser.close();
});

test('Gwain-myeon is not mislabeled as a legal ri', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
  const rows = await page.evaluate(async () => {
    const original = vworldJsonp;
    try {
      vworldJsonp = async (_path, params) => ({ response: { status: ['L3', 'L4'].includes(params.category) ? 'OK' : 'NOT_FOUND', result: { items: ['L3', 'L4'].includes(params.category) ? [
        { id: params.category, title: '경기도 포천시 관인면', point: { x: '127.234427', y: '38.123743' } },
      ] : [] } } });
      return (await vworldDistrictSearch('관인면')).map((row) => ({ name: row.disp, level: row.adminLevel }));
    } finally { vworldJsonp = original; }
  });
  expect(rows).toEqual([{ name: '경기도 포천시 관인면', level: 'L3' }]);
  await context.close();
  await browser.close();
});

test('administrative district search highlights real boundaries on desktop and mobile', async () => {
  const browser = await chromium.launch(process.platform === 'darwin'
    ? { headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' }
    : { headless: true });
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const context = await browser.newContext({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500 });
    await context.route('https://api.vworld.kr/**', async (route) => {
      const url = new URL(route.request().url()), callback = url.searchParams.get('callback');
      let data = { response: { status: 'NOT_FOUND' } };
      if (url.pathname === '/req/search' && url.searchParams.get('type') === 'district' && url.searchParams.get('category') === 'L2') {
        data = { response: { status: 'OK', result: { items: [{ id: '51110', title: '강원특별자치도 춘천시', point: { x: '127.7301309', y: '37.88134015' } }] } } };
      } else if (url.pathname === '/req/data' && url.searchParams.get('data') === 'LT_C_ADSIGG_INFO') {
        data = { response: { status: 'OK', result: { featureCollection: { features: [{ type: 'Feature', properties: { full_nm: '강원특별자치도 춘천시' }, geometry: { type: 'Polygon', coordinates: [[[127.55, 37.75], [127.90, 37.75], [127.90, 38.02], [127.55, 38.02], [127.55, 37.75]]] } }] } } } };
      }
      await route.fulfill({ status: 200, contentType: 'application/javascript', body: `${callback}(${JSON.stringify(data)})` });
    });
    const page = await context.newPage(), errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => hideGate());
    const groupedCity = await page.evaluate(async () => {
      const original = vworldJsonp;
      vworldJsonp = async (_path, params) => ({ response: { status: params.category === 'L2' ? 'OK' : 'NOT_FOUND', result: { items: params.category === 'L2' ? [
        { id: '41111', title: '경기도 수원시 장안구', point: { x: '127.0', y: '37.3' } },
        { id: '41113', title: '경기도 수원시 권선구', point: { x: '126.9', y: '37.2' } },
      ] : [] } } });
      const rows = await vworldDistrictSearch('수원시');
      vworldJsonp = original;
      return rows.map((row) => ({ name: row.disp, level: row.adminLevel, points: row.adminPoints.length }));
    });
    expect(groupedCity).toEqual([{ name: '경기도 수원시', level: 'L2GROUP', points: 2 }]);
    const boundaryCleanup = await page.evaluate(() => {
      const main = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]];
      const hole = [[2, 2], [3, 2], [3, 3], [2, 3], [2, 2]];
      const tiny = [[20, 20], [20.1, 20], [20.1, 20.1], [20, 20.1], [20, 20]];
      const dominant = _adminDisplayGeometry({ type: 'MultiPolygon', coordinates: [[main, hole], [tiny]] });
      const islandA = [[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]];
      const islandB = [[4, 0], [6, 0], [6, 2], [4, 2], [4, 0]];
      const islands = _adminDisplayGeometry({ type: 'MultiPolygon', coordinates: [[islandA], [islandB]] });
      return { dominantPolygons: dominant.coordinates.length, dominantRings: dominant.coordinates[0].length, islandPolygons: islands.coordinates.length };
    });
    expect(boundaryCleanup).toEqual({ dominantPolygons: 1, dominantRings: 1, islandPolygons: 2 });
    const mdlCleanup = await page.evaluate(() => {
      const ring = [[0, -1], [2, -1], [2, 2], [1, 3], [0, 2], [0, -1]];
      const clipped = _clipAdminRingToMdl(ring, [[-0.5, 0], [2.5, 0]]);
      return { maxLat: Math.max.apply(null, clipped.map((point) => point[1])), closed: clipped[0][0] === clipped.at(-1)[0] && clipped[0][1] === clipped.at(-1)[1] };
    });
    expect(mdlCleanup.maxLat).toBeLessThanOrEqual(0.000001);
    expect(mdlCleanup.closed).toBe(true);
    await expect(page.locator('#srchQ')).toHaveAttribute('placeholder', '장소·주소·행정구역 검색');
    await page.locator('#srchQ').fill('춘천시');
    await page.locator('#srchForm button').click();
    await expect(page.locator('.sr-head', { hasText: '행정구역' })).toBeVisible();
    await expect(page.locator('.sr-item', { hasText: '강원특별자치도 춘천시 · 시·군·구' })).toBeVisible();
    const resultBox = await page.locator('#srchRes').boundingBox();
    expect(resultBox.y + resultBox.height).toBeLessThanOrEqual(viewport.height);
    await page.locator('.sr-item', { hasText: '강원특별자치도 춘천시 · 시·군·구' }).click();
    await expect(page.locator('#adminFocusBar')).toHaveClass(/on/);
    expect(await page.locator('.admin-focus-name').textContent()).toBe('강원특별자치도 춘천시');
    expect(await page.evaluate(() => ({ layers: _adminAreaLayer.getLayers().length, pointerEvents: getComputedStyle(_adminAreaPane).pointerEvents }))).toEqual({ layers: 2, pointerEvents: 'none' });
    await page.locator('.admin-focus-x').click();
    await expect(page.locator('#adminFocusBar')).not.toHaveClass(/\bon\b/);
    expect(await page.evaluate(() => _adminAreaLayer)).toBeNull();
    expect(errors).toEqual([]);
    await context.close();
  }
  await browser.close();
});
