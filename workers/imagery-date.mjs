const JOB='imgjob:v1:', RESULT='imgdate:v1:';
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
export async function handleImageryDate(req,env,deps){
  const u=new URL(req.url),path=u.pathname;if(!['/imagery-date','/imagery-date-jobs'].includes(path))return null;
  const origin=req.headers.get('Origin')||new URL(env.SITE_URL||'https://canoe.crowdbase.kr').origin;
  const cors={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Headers':'Content-Type, X-Imagery-Processor-Key','Access-Control-Allow-Methods':'GET, POST, OPTIONS',Vary:'Origin'};
  const J=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{...cors,'Content-Type':'application/json','Cache-Control':'no-store'}});
  if(!deps.allowed(req,env))return J({error:'origin'},403);if(req.method==='OPTIONS')return new Response(null,{headers:cors});
  if(!env.PLACES)return J({status:'unavailable'},503);const kv=env.PLACES;
  if(path==='/imagery-date-jobs'){
    if(!env.IMAGERY_PROCESSOR_KEY||!deps.safeEqual(req.headers.get('X-Imagery-Processor-Key')||'',env.IMAGERY_PROCESSOR_KEY))return J({error:'auth'},401);
    if(req.method==='GET'){const rows=await kv.list({prefix:JOB,limit:8});const items=await Promise.all(rows.keys.map(k=>kv.get(k.name,'json')));return J({jobs:items.filter(Boolean)});}
    if(req.method!=='POST')return J({error:'method'},405);
    let body;try{const text=await req.text();if(text.length>16000)return J({error:'size'},413);body=JSON.parse(text);}catch{return J({error:'json'},400);}
    if(!/^\d{2}:\d{2}\.\d{4}:\d{3}\.\d{4}$/.test(body.id||'')||!validResult(body.result))return J({error:'result'},400);
    const job=await kv.get(JOB+body.id,'json');if(!job||job.revision!==body.revision)return J({error:'stale'},409);const b=body.result;
    const result={status:b.status,checkedAt:new Date().toISOString(),lat:job.lat,lng:job.lng,z:job.z,
      ...(b.status==='matched'?{date:b.date,confidence:'원본 대조 추정',fingerprints:b.fingerprints,inliers:Number(b.inliers),nearInliers:Number(b.nearInliers),originalPhoto:String(b.originalPhoto||'').slice(0,100),metadataUrl:String(b.metadataUrl||'').startsWith('https://map.ngii.go.kr/ms/map/airMetaQuery.do?')?b.metadataUrl:null}:{reason:['low_texture','source_not_matched','source_unavailable','original_records_unavailable'].includes(b.reason)?b.reason:'source_unavailable',...(/^20\d{2}$/.test(String(b.productionYear||''))?{productionYear:String(b.productionYear)}:{})})};
    await kv.put(RESULT+body.id,JSON.stringify(result),{expirationTtl:b.status==='matched'?30*86400:b.status==='failed'?600:86400});await kv.delete(JOB+body.id);return J({ok:true});
  }
  if(req.method!=='GET')return J({error:'method'},405);const point=imageryPoint(u.searchParams);if(!point)return J({status:'outside_source_coverage'},400);
  const ip=req.headers.get('CF-Connecting-IP')||'0';if(await deps.rateLimited(env,'imagery-date-read',ip,90))return J({error:'rate'},429);
  const saved=await kv.get(RESULT+point.id,'json');
  let job=await kv.get(JOB+point.id,'json');
  if(!job&&saved&&u.searchParams.get('refresh')!=='1'&&(saved.status!=='failed'||Date.now()-Date.parse(saved.checkedAt)<600000))return J(saved);
  if(!job){if(await deps.rateLimited(env,'imagery-date-queue',ip,6))return J({status:'busy'},429);const count=await kv.list({prefix:JOB,limit:101});if(count.keys.length>=100)return J({status:'busy'},503);job={...point,revision:crypto.randomUUID(),requestedAt:new Date().toISOString()};await kv.put(JOB+point.id,JSON.stringify(job),{expirationTtl:2*86400});}
  return J({status:'queued',requestedAt:job.requestedAt,lat:job.lat,lng:job.lng,z:job.z});
}
