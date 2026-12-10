import {imageryStorage} from './imagery-storage.mjs';
const JOB='imgjob:v1:', RESULT='imgdate:v1:', AREA='imgarea:v1:';
export function tileAt(point){const n=2**point.z;return {x:Math.floor((point.lng+180)/360*n),y:Math.floor((1-Math.asinh(Math.tan(point.lat*Math.PI/180))/Math.PI)/2*n)};}
export function coverageContains(point,ring){if(!Array.isArray(ring)||ring.length<4)return false;let inside=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const a=ring[i],b=ring[j];if((a[1]>point.lat)!==(b[1]>point.lat)&&point.lng<(b[0]-a[0])*(point.lat-a[1])/(b[1]-a[1])+a[0])inside=!inside;}return inside;}
function coverageOK(ring,point){if(!Array.isArray(ring)||ring.length<4||ring.length>100)return false;const n=2**point.z,t=tileAt(point);return ring.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)&&p[0]>=((t.x-1)/n*360-180)&&p[0]<=((t.x+2)/n*360-180)&&p[1]>=Math.atan(Math.sinh(Math.PI*(1-2*(t.y+2)/n)))*180/Math.PI&&p[1]<=Math.atan(Math.sinh(Math.PI*(1-2*(t.y-1)/n)))*180/Math.PI);}
async function storeAreas(kv,result){const points=result.coverage;if(!points)return;const z=result.z,n=2**z;const xs=points.map(p=>Math.floor((p[0]+180)/360*n)),ys=points.map(p=>Math.floor((1-Math.asinh(Math.tan(p[1]*Math.PI/180))/Math.PI)/2*n));for(let x=Math.min(...xs);x<=Math.max(...xs);x++)for(let y=Math.min(...ys);y<=Math.max(...ys);y++){const key=AREA+z+':'+x+':'+y;const old=await kv.get(key,'json')||[];const rows=[result,...old.filter(r=>r.originalPhoto!==result.originalPhoto||Math.hypot(r.lat-result.lat,r.lng-result.lng)>.0001)].slice(0,6);await kv.put(key,JSON.stringify(rows),{expirationTtl:30*86400});}}
export function imageryPoint(search){
  const a=search.get('lat'),b=search.get('lng');if(a===null||b===null||!a.trim()||!b.trim())return null;
  const lat=Number(a),lng=Number(b),z=Number(search.get('z')||16);
  if(!Number.isFinite(lat)||!Number.isFinite(lng)||lat<33||lat>39||lng<124||lng>132||!Number.isInteger(z)||z<16||z>19)return null;
  const y=lat.toFixed(4),x=lng.toFixed(4);return {lat:Number(y),lng:Number(x),z,id:`${z}:${y}:${x}`};
}
export function validResult(b){
  if(!b||!['matched','unresolved','failed'].includes(b.status))return false;if(b.status!=='matched')return true;
  if(!/^\d{8}$/.test(b.date)||!Array.isArray(b.fingerprints)||!b.fingerprints.length||b.fingerprints.length>9||!Number.isFinite(Number(b.inliers))||Number(b.inliers)<30||!Number.isFinite(Number(b.nearInliers))||Number(b.nearInliers)<8)return false;
  const date=new Date(b.date.slice(0,4)+'-'+b.date.slice(4,6)+'-'+b.date.slice(6,8)+'T00:00:00Z');
  if(!Number.isFinite(date.getTime())||date.toISOString().slice(0,10).replaceAll('-','')!==b.date||date.getTime()>Date.now())return false;
  return b.fingerprints.every(f=>f&&/^https:\/\/xdworld\.vworld\.kr\/2d\/Satellite\/service\/(?:16|17|18|19)\/\d{1,7}\/\d{1,7}\.jpeg$/.test(f.url)&&/^[a-f0-9]{64}$/.test(f.sha256));
}
async function handleImageryDateInner(req,env,deps){
  const u=new URL(req.url),path=u.pathname;if(!['/imagery-date','/imagery-date-jobs','/imagery-analysis-status'].includes(path))return null;
  const origin=req.headers.get('Origin')||new URL(env.SITE_URL||'https://canoe.crowdbase.kr').origin;
  const cors={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Headers':'Content-Type, X-Imagery-Processor-Key','Access-Control-Allow-Methods':'GET, POST, OPTIONS',Vary:'Origin'};
  const J=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{...cors,'Content-Type':'application/json','Cache-Control':'no-store'}});
  if(!deps.allowed(req,env))return J({error:'origin'},403);if(req.method==='OPTIONS')return new Response(null,{headers:cors});
  if(!env.PLACES&&!env.IMAGERY_STORE)return J({status:'unavailable'},503);const kv=imageryStorage(env);
  if(path==='/imagery-analysis-status'){
    if(req.method==='GET')return J(await kv.get('imgbatch:status','json')||{status:'not_started'});
    if(req.method!=='POST')return J({error:'method'},405);
    if(!env.IMAGERY_PROCESSOR_KEY||!deps.safeEqual(req.headers.get('X-Imagery-Processor-Key')||'',env.IMAGERY_PROCESSOR_KEY))return J({error:'auth'},401);
    let b;try{const text=await req.text();if(text.length>16000)return J({error:'size'},413);b=JSON.parse(text);}catch{return J({error:'json'},400);}
    if(!['running','complete','interrupted','failed'].includes(b.status)||!Number.isInteger(b.total)||b.total<0||b.total>20000||!Number.isInteger(b.processed)||b.processed<0||b.processed>b.total)return J({error:'status'},400);
    const status={status:b.status,checkedAt:new Date().toISOString(),total:b.total,processed:b.processed,matched:Number(b.matched)||0,additionalReview:Number(b.additionalReview)||0,failed:Number(b.failed)||0,published:Number(b.published)||0,esriMatched:Number(b.esriMatched)||0,esriFailed:Number(b.esriFailed)||0,retryPending:Number(b.retryPending)||0,lakes:Array.isArray(b.lakes)?b.lakes.slice(0,30).map(r=>({lake:String(r.lake||'').slice(0,40),total:Number(r.total)||0,processed:Number(r.processed)||0,matched:Number(r.matched)||0})):[]};
    await kv.put('imgbatch:status',JSON.stringify(status));return J({ok:true});
  }
  if(path==='/imagery-date-jobs'){
    if(!env.IMAGERY_PROCESSOR_KEY||!deps.safeEqual(req.headers.get('X-Imagery-Processor-Key')||'',env.IMAGERY_PROCESSOR_KEY))return J({error:'auth'},401);
    if(req.method==='GET'){const rows=await kv.list({prefix:JOB,limit:8});const items=await Promise.all(rows.keys.map(k=>kv.get(k.name,'json')));return J({jobs:items.filter(Boolean)});}
    if(req.method!=='POST')return J({error:'method'},405);
    let body;try{const text=await req.text();if(text.length>16000)return J({error:'size'},413);body=JSON.parse(text);}catch{return J({error:'json'},400);}
    if(!/^\d{2}:\d{2}\.\d{4}:\d{3}\.\d{4}$/.test(body.id||'')||!validResult(body.result))return J({error:'result'},400);
    let job;
    if(body.batch===true){job=imageryPoint(new URLSearchParams(body.point||{}));if(!job||job.id!==body.id)return J({error:'point'},400);}
    else{job=await kv.get(JOB+body.id,'json');if(!job||job.revision!==body.revision)return J({error:'stale'},409);}
    const b=body.result;
    const result={status:b.status,checkedAt:new Date().toISOString(),lat:job.lat,lng:job.lng,z:job.z,
      ...(b.status==='matched'?{date:b.date,confidence:'원본 대조 추정',fingerprints:b.fingerprints,inliers:Number(b.inliers),nearInliers:Number(b.nearInliers),originalPhoto:String(b.originalPhoto||'').slice(0,100),...(coverageOK(b.coverage,job)?{coverage:b.coverage}:{}),metadataUrl:String(b.metadataUrl||'').startsWith('https://map.ngii.go.kr/ms/map/airMetaQuery.do?')?b.metadataUrl:null}:{reason:['low_texture','source_not_matched','source_unavailable','original_records_unavailable'].includes(b.reason)?b.reason:'source_unavailable',...(/^20\d{2}$/.test(String(b.productionYear||''))?{productionYear:String(b.productionYear)}:{})})};
    await kv.put(RESULT+body.id,JSON.stringify(result),{expirationTtl:b.status==='matched'?30*86400:b.status==='failed'?600:86400});if(body.batch!==true)await kv.delete(JOB+body.id);if(result.status==='matched')await storeAreas(kv,result);return J({ok:true});
  }
  if(req.method!=='GET')return J({error:'method'},405);const point=imageryPoint(u.searchParams);if(!point)return J({status:'outside_source_coverage'},400);
  const ip=req.headers.get('CF-Connecting-IP')||'0';if(await deps.rateLimited(env,'imagery-date-read',ip,90))return J({error:'rate'},429);
  const saved=await kv.get(RESULT+point.id,'json');
  let job=await kv.get(JOB+point.id,'json');
  if(!job&&u.searchParams.get('refresh')!=='1'&&saved?.status!=='matched'){
    const t=tileAt(point),areas=await kv.get(AREA+point.z+':'+t.x+':'+t.y,'json')||[];
    const matches=areas.filter(r=>coverageContains(point,r.coverage));
    if(matches.length&&new Set(matches.map(r=>r.date)).size===1)return J(matches[0]);
  }
  if(!job&&saved&&u.searchParams.get('refresh')!=='1'&&(saved.status!=='failed'||Date.now()-Date.parse(saved.checkedAt)<600000))return J(saved);
  if(!job){if(await deps.rateLimited(env,'imagery-date-queue',ip,6))return J({status:'busy'},429);const count=await kv.list({prefix:JOB,limit:101});if(count.keys.length>=100)return J({status:'busy'},503);job={...point,revision:crypto.randomUUID(),requestedAt:new Date().toISOString()};await kv.put(JOB+point.id,JSON.stringify(job),{expirationTtl:2*86400});}
  return J({status:'queued',requestedAt:job.requestedAt,lat:job.lat,lng:job.lng,z:job.z});
}

export async function handleImageryDate(req,env,deps){
  try{return await handleImageryDateInner(req,env,deps);}
  catch(error){
    const authorized=!!env.IMAGERY_PROCESSOR_KEY&&deps.safeEqual(req.headers.get('X-Imagery-Processor-Key')||'',env.IMAGERY_PROCESSOR_KEY);
    const body={status:'unavailable',error:'imagery_storage_unavailable',...(authorized?{reason:String(error.message||error).slice(0,350)}:{})};
    return new Response(JSON.stringify(body),{status:503,headers:{'Content-Type':'application/json','Cache-Control':'no-store','Access-Control-Allow-Origin':req.headers.get('Origin')||new URL(env.SITE_URL||'https://canoe.crowdbase.kr').origin,'Vary':'Origin'}});
  }
}
