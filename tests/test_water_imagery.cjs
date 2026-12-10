const assert=require('node:assert/strict');
const c=require('../assets/water-imagery.js');
assert.equal(c.numeric(' '),null);assert.equal(c.numeric(null),null);
const now=Date.parse('2026-12-10T12:00:00+09:00');
assert(c.fresh({t:'202612101150',swl:'129.479',src:'10M'},now));
for(const r of [{t:'202612090000',swl:'129'},{t:'202612101150',swl:' '},{t:'202612101150',swl:'129',src:'1D'},{t:'202612101300',swl:'129'}])assert.equal(c.fresh(r,now),false);
assert.equal(c.captureDate('20250230'),null);
assert.equal(c.chooseEsri([{attributes:{SRC_DATE:20221112,MinMapLevel:12,MaxMapLevel:18,DrawOrder:80}}],10),null);
assert.equal(c.chooseEsri([{attributes:{SRC_DATE:20221112,MinMapLevel:12,MaxMapLevel:18,DrawOrder:80}}],16).date,'20221112');
const fc=JSON.parse(require('node:fs').readFileSync(require('node:path').join(__dirname,'../assets/waterlevel-lakes.json'),'utf8'));
assert.equal(fc.features.length,21);
for(const f of fc.features){
 assert(/^\d{7}$/.test(f.properties.cd));
 const rings=f.geometry.type==='Polygon'?[f.geometry.coordinates]:f.geometry.coordinates;
 let found=false;
 for(const p of rings){for(const xy of p[0]){if(c.lakeMatches(xy[1],xy[0],fc).some(x=>x.cd===f.properties.cd)){found=true;break;}}if(found)break;}
 assert(found,f.properties.lake+' must resolve inside its own geometry');
}
assert(c.lakeMatches(36.9314,128.04133,fc).some(x=>x.cd==='1003110'));
assert.equal(c.lakeMatches(37.55,126.97,fc).length,0);
assert.equal(c.lakeMatches(36.98,128.35,fc).some(x=>x.cd==='1003110'),false);
console.log('water imagery data guards and 21 lake footprints: OK');
