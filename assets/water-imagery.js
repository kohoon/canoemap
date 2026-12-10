/* Selected-location imagery/water-level comparison. No safety or shoreline prediction. */
(function(root){
'use strict';
const ESRI='https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/4/query';
let generation=0,active=null,catalogPromise=null;
const dayCache=new Map();
const esc=x=>String(x==null?'':x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function numeric(v){if(v==null||String(v).trim()==='')return null;const n=Number(v);return Number.isFinite(n)?n:null;}
function parseTime(s){s=String(s||'');if(!/^\d{12}$/.test(s))return null;const iso=s.slice(0,4)+'-'+s.slice(4,6)+'-'+s.slice(6,8)+'T'+s.slice(8,10)+':'+s.slice(10,12)+':00+09:00';const n=Date.parse(iso);if(!Number.isFinite(n))return null;return n;}
function fresh(rec,now=Date.now()){const t=parseTime(rec&&rec.t),v=numeric(rec&&rec.swl);return t!==null&&v!==null&&v>0&&now-t<=90*60000&&now-t>=-10*60000&&rec.src!=='1D';}
function ringContains(point,ring){let inside=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const a=ring[i],b=ring[j];if((a[1]>point[1])!==(b[1]>point[1])&&point[0]<(b[0]-a[0])*(point[1]-a[1])/(b[1]-a[1])+a[0])inside=!inside;}return inside;}
function edgeDistance(p,a,b){const sx=111320*Math.cos(p[1]*Math.PI/180),sy=111320;const ax=(a[0]-p[0])*sx,ay=(a[1]-p[1])*sy,bx=(b[0]-p[0])*sx,by=(b[1]-p[1])*sy,dx=bx-ax,dy=by-ay;const t=Math.max(0,Math.min(1,-(ax*dx+ay*dy)/(dx*dx+dy*dy||1)));return Math.hypot(ax+t*dx,ay+t*dy);}
function captureDate(n){const s=String(n||'');if(!/^\d{8}$/.test(s))return null;const t=Date.parse(s.slice(0,4)+'-'+s.slice(4,6)+'-'+s.slice(6,8)+'T00:00:00Z');return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10).replace(/-/g,'')===s?s:null;}
function chooseEsri(features,zoom){const rows=(features||[]).map(f=>f.attributes||{}).filter(a=>Number(a.MinMapLevel)<=zoom&&Number(a.MaxMapLevel)>=zoom);rows.sort((a,b)=>Number(b.DrawOrder)-Number(a.DrawOrder));const a=rows[0];return a&&captureDate(a.SRC_DATE)?{date:captureDate(a.SRC_DATE),confidence:'촬영정보 확인'}:null;}
async function request(url,type='json'){const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),14000);try{const r=await fetch(url,{signal:ctl.signal});if(!r.ok)throw Error('조회 실패');return type==='bytes'?await r.arrayBuffer():await r.json();}finally{clearTimeout(timer);}}
function fmtDate(s){return s.slice(0,4)+'.'+s.slice(4,6)+'.'+s.slice(6,8);}
function fmtTime(s){return String(s).replace(/^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})$/,'$1.$2.$3 $4:$5');}
function close(){generation++;if(active){active.api.clearSelection();active.el.remove();const focus=active.focus;active=null;if(focus&&focus.isConnected)focus.focus();}}
function switchMap(source){if(active)active.api.setSource(source);}
async function esriAt(a,zoom){const q=new URLSearchParams({f:'json',geometry:a.lng+','+a.lat,geometryType:'esriGeometryPoint',inSR:'4326',spatialRel:'esriSpatialRelIntersects',outFields:'SRC_DATE,MinMapLevel,MaxMapLevel,DrawOrder',returnGeometry:'false'});const j=await request(ESRI+'?'+q);if(j.error)throw Error('영상정보 조회 실패');return chooseEsri(j.features,zoom);}
async function vworldAt(a,api,zoom,progress,valid){
  if(a.lat<33||a.lat>39||a.lng<124||a.lng>132)return {status:'outside_source_coverage'};
  const q=new URLSearchParams({lat:a.lat,lng:a.lng,z:Math.max(16,Math.min(19,zoom))});
  let result=await request(api.worker+'/imagery-date?'+q);
  const start=Date.now();
  while(valid()){
    if(result.status==='matched'){
      const verified=await Promise.all((result.fingerprints||[]).map(async f=>{
        if(!/^https:\/\/xdworld\.vworld\.kr\/2d\/Satellite\/service\/(16|17|18|19)\/\d+\/\d+\.jpeg$/.test(f.url))return false;
        const bytes=await request(f.url,'bytes');const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(n=>n.toString(16).padStart(2,'0')).join('');return hash===f.sha256;
      }));
      if(verified.length&&verified.every(Boolean))return {...result,date:captureDate(result.date)};
      result=await request(api.worker+'/imagery-date?'+q+'&refresh=1');
    }
    if(result.status!=='queued')return result;
    progress('원본 항공사진 대조 중…');
    if(Date.now()-start>110000)return {status:'queued'};
    await new Promise(resolve=>setTimeout(resolve,8000));if(!valid())return {status:'queued'};
    result=await request(api.worker+'/imagery-date?'+q);
  }
  return {status:'queued'};
}
function lakeMatches(lat,lng,fc){
  const point=[lng,lat],matches=[];
  for(const f of fc.features||[]){
    const p=f.properties||{};if(p.lake==='충주호'&&lng>128.30)continue;
    if(Math.hypot((lng-p.damLng)*111320*Math.cos(lat*Math.PI/180),(lat-p.damLat)*111320)<300)continue;
    const polygons=f.geometry.type==='MultiPolygon'?f.geometry.coordinates:[f.geometry.coordinates];
    let distance=Infinity,inside=false;
    for(const rings of polygons){if(ringContains(point,rings[0])&&!rings.slice(1).some(r=>ringContains(point,r)))inside=true;
      for(const ring of rings)for(let i=1;i<ring.length;i++)distance=Math.min(distance,edgeDistance(point,ring[i-1],ring[i]));}
    if(inside||distance<=300)matches.push({...p,distance:inside?0:distance});
  }
  const inside=matches.filter(x=>x.distance===0);return (inside.length?inside:matches).sort((a,b)=>a.distance-b.distance);
}
async function bounded(promise){let timer;try{return await Promise.race([promise,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('조회 시간 초과')),16000);})]);}finally{clearTimeout(timer);}}
async function historical(api,date,lake){const key=lake.cd+':'+date;const cached=dayCache.get(key);if(cached&&Date.now()-cached.ts<3600000)return cached.value;const value=await api.day(date,lake);if(value!==null)dayCache.set(key,{value,ts:Date.now()});return value;}
async function open(a,api,chosen){
  close();const seq=++generation,focus=document.activeElement;const el=document.createElement('section');el.id='waterImageryPanel';el.className='water-imagery-panel';el.setAttribute('role','dialog');el.setAttribute('aria-label','수위·위성사진 비교');
  el.innerHTML='<header><button type="button" data-back>‹ 위치 정보</button><button type="button" data-close aria-label="비교 닫기">×</button></header><div class="wic-content" aria-live="polite"><h2>수위·위성사진 비교</h2><p>선택 지점을 확인하고 있습니다…</p></div>';document.body.append(el);active={el,api,focus};api.select(a);
  el.querySelector('[data-close]').onclick=close;el.querySelector('[data-back]').onclick=()=>{close();api.back(a);};el.addEventListener('keydown',e=>{if(e.key==='Escape'){e.stopPropagation();close();}});el.querySelector('[data-back]').focus();
  const body=el.querySelector('.wic-content'),valid=()=>seq===generation&&el.isConnected;
  try{
    if(!catalogPromise)catalogPromise=request('/assets/waterlevel-lakes.json?v=20261210b').catch(e=>{catalogPromise=null;throw e;});
    const catalog=await catalogPromise;if(!valid())return;const lakes=lakeMatches(a.lat,a.lng,catalog);
    const lake=chosen?lakes.find(x=>x.cd===chosen):lakes.length===1?lakes[0]:null;
    body.innerHTML='<div class="wic-eyebrow">'+esc(lake?lake.lake:'선택 지점')+'</div><h2>수위·위성사진 비교</h2><p class="wic-coord">'+a.lat.toFixed(5)+', '+a.lng.toFixed(5)+'</p>'+(lakes.length>1?'<label class="wic-lake-label">비교할 수역<select class="wic-lake-select"><option value="">수역 선택</option>'+lakes.map(x=>'<option value="'+x.cd+'"'+(lake&&lake.cd===x.cd?' selected':'')+'>'+esc(x.lake)+' · '+esc(x.dam)+'</option>').join('')+'</select></label>':'')+'<div id="wic-current">수위 조회 중…</div><div class="wic-comparisons"></div>';
    const picker=body.querySelector('select');if(picker)picker.onchange=()=>open(a,api,picker.value);
    const source=api.source()==='vworld'?'vworld':'esri',zoom=Math.floor(api.zoom());
    const currentPromise=lake?bounded(api.current(lake)).catch(()=>null):Promise.resolve(null);
    const captures={esri:esriAt(a,Math.min(18,Math.max(0,zoom))).catch(()=>({status:'unavailable'}))};
    const cards=body.querySelector('.wic-comparisons');
    for(const key of [source,source==='esri'?'vworld':'esri']){const card=document.createElement('section');card.className='wic-card';card.dataset.source=key;card.innerHTML='<div class="wic-card-title"><b>'+(key==='esri'?'Esri':'브이월드')+'</b>'+(key===source?'<span>보고 있는 지도</span>':'')+'</div><div class="wic-result">촬영정보 확인 중…</div><button type="button" data-map="'+key+'">지도 보기 ↗</button>';card.querySelector('button').onclick=()=>{switchMap(key);open(a,api,lake&&lake.cd);};cards.append(card);}
    const progress=text=>{if(valid())cards.querySelector('[data-source="vworld"] .wic-result').textContent=text;};
    captures.vworld=vworldAt(a,api,zoom,progress,valid).catch(()=>({status:'unavailable'}));
    const rec=await currentPromise;if(!valid())return;const isFresh=fresh(rec),level=numeric(rec&&rec.swl);
    body.querySelector('#wic-current').innerHTML=level!==null?'<div class="wic-current"><span>'+(!isFresh?'최근 관측 수위 · 현재 판정 불가':esc(lake.dam)+' 현재 수위')+'</span><strong>'+level.toFixed(2)+' <small>m</small></strong><p>'+esc(fmtTime(rec.t))+' 관측 · 해발 기준</p>'+(isFresh&&numeric(lake.nwl)!==null?'<div class="wic-full">상시만수위 '+lake.nwl+'m 대비 <b>'+Math.abs(lake.nwl-level).toFixed(2)+'m '+(level>lake.nwl?'높음':'낮음')+'</b></div>':'')+(!isFresh?'<p class="wic-stale">최신 관측값이 없어 현재와의 차이는 표시하지 않습니다.</p>':'')+'</div>':'<p class="wic-stale">'+(lakes.length>1&&!lake?'수역을 선택하면 해당 관측소의 수위와 비교합니다.':lake?'현재 수위를 불러오지 못했습니다.':'이 지점은 연결된 호수 수위관측소가 없어 촬영정보만 표시합니다.')+'</p>';
    body.insertAdjacentHTML('beforeend','<p class="wic-note">수위 높이 비교이며 현재 물가나 카누 이용 가능 여부를 판정하지 않습니다.</p><details><summary>촬영정보와 비교 기준</summary><p>Esri: 선택 지점·확대 단계의 제공자 촬영정보.<br>브이월드: 국토정보플랫폼 원본 사진과 자동 대조한 추정. 처음 조회하는 지점은 대조에 시간이 걸릴 수 있으며 결과를 재사용합니다. 확대영상 기준으로 비교합니다.<br>영상이 변경되면 재대조합니다. 원본과 연결되지 않는 경우 촬영일이 없다는 뜻은 아닙니다.<br>과거 수위는 촬영 당일 일자료이며 촬영 순간의 수위가 아닙니다.<br>수위 출처: 한강홍수통제소.</p></details>');
    await Promise.all(['esri','vworld'].map(async key=>{
      const capture=await captures[key];if(!valid())return;const slot=cards.querySelector('[data-source="'+key+'"] .wic-result');
      if(!capture||!capture.date){const status=capture&&capture.status;slot.innerHTML='<p>'+(status==='queued'?'원본 대조 진행 중':status==='unresolved'?(capture.reason==='original_records_unavailable'?'원본 촬영기록 연결 필요':'원본 대조 추가 확인 필요'):status==='outside_source_coverage'?'국내 원본 영상 대조 범위 밖':'촬영정보 조회 재시도 필요')+'</p><small>'+(status==='queued'?'대조가 끝나면 이 지점의 결과가 저장됩니다. 다시 열어 확인할 수 있습니다.':status==='unresolved'?(capture.productionYear?esc(capture.productionYear)+'년 제작영상과 일치하지만 공개된 원본 촬영일 기록을 연결하지 못했습니다.':'대조 근거가 부족해 촬영일을 확정하지 않았습니다.'):'해당 사진의 원본 촬영기록 연결 상태입니다.')+'</small>';return;}
      const old=lake?await historical(api,capture.date,lake).catch(()=>null):null;if(!valid())return;
      slot.innerHTML='<span class="wic-confidence">'+esc(capture.confidence||'촬영정보 확인')+'</span><p>'+fmtDate(capture.date)+(key==='vworld'?' 추정':'')+(lake?' · '+(old===null?'당시 수위 조회 불가':'당시 '+old.toFixed(2)+'m'):'')+'</p>'+(isFresh&&old!==null?'<strong>사진보다 현재 '+(Math.abs(level-old)<.005?'수위 차이 없음':Math.abs(level-old).toFixed(2)+'m '+(level>old?'높음':'낮음'))+'</strong>':'');
    }));
  }catch(e){if(valid())body.innerHTML='<h2>수위·위성사진 비교</h2><p>비교 자료를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.</p>';}
}
root.CanoeWaterImagery={open,close,fresh,chooseEsri,numeric,captureDate,lakeMatches};
if(typeof module!=='undefined')module.exports=root.CanoeWaterImagery;
})(typeof window==='undefined'?globalThis:window);
