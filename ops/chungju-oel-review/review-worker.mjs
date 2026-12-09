function encode(bytes) { let out=''; for(let i=0;i<bytes.length;i+=16384)out+=String.fromCharCode(...bytes.subarray(i,i+16384)); return btoa(out); }
import plan from './plan.json';
export default { async fetch(request, env) {
 if(request.headers.get('Authorization')!=='Bearer '+env.REVIEW_TOKEN)return new Response('forbidden',{status:403});
 const receipt=[];
 if(plan.write){
  for(const p of plan.camps){
   const arr=await env.PLACES.get('obstacles','json')||[];
   if(!Array.isArray(arr))throw new Error('invalid obstacle store');
   const existing=p.reuseId?arr.find(x=>x.id===p.reuseId):null;
   if(p.reuseId&&(!existing||!['푸들섬','악어섬 · 푸들섬','푸들섬(악어섬)'].includes(existing.name)||!['유명지','캠핑사이트'].includes(existing.type)))throw new Error('existing point changed');
   const near=arr.find(x=>!x.del&&x.type==='캠핑사이트'&&Math.hypot((x.lat-p.lat)*111000,(x.lng-p.lng)*89000)<65);
   if(near&&(!p.reuseId||near.id!==p.id)){receipt.push({status:'existing',id:near.id,name:near.name,lat:near.lat,lng:near.lng});continue;}
   if(!existing&&arr.some(x=>x.id===p.id))throw new Error('id conflict');
   const {reuseId,...fields}=p;
   const created={...(existing||{}),...fields,type:'캠핑사이트',kakaoUrl:'',t:existing?.t||Date.now()};
   if(existing)arr.splice(arr.indexOf(existing),1,created);else arr.unshift(created);
   await env.PLACES.put('obstacles',JSON.stringify(arr));
   const verified=(await env.PLACES.get('obstacles','json')).find(x=>x.id===p.id);
   if(!verified||verified.lat!==p.lat||verified.lng!==p.lng)throw new Error('verification failed');
   receipt.push({status:existing?'updated':'created',...verified});
  }
 }

 const values={}; for(const key of ['launch_sites_v1','placeover','placecat','places','obstacles']) values[key]=await env.PLACES.get(key,'json');
 const plain=new TextEncoder().encode(JSON.stringify({captured_at:new Date().toISOString(),receipt,values}));
 const rsa=await crypto.subtle.importKey('spki',Uint8Array.from(atob('MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAj1JseYC2pzAZx45DdlHYujPDpFxN8TFdJUIpIv+1y9MhwLp5qwdoqveC8DZ0UY+pWwPt9ktsy9TL+xBbZfDwagjP0bsngGii9Q9FnpIXdSGlRthlf/qX9rAdEEI14EEjr1SAp6iZ+XbAWJM0K3+Y6O5wlX+maZPGroTlrukQQAvJ9vOpe5ayNA67IUM3a7C95lj+OF7GGNlLebGPwo/zi2DoxNQK0BwPmvCX7FoillUrr/44o0NOWlnFrX5U7mW6SCQRmZqQzjG+wftHbuoCiCyaFQXnkSpR9ixtUWnxC1Kg94oOvg50JhsWCiDb9mp/rx2WwFQRoJFnqmJG0HLSo6Tc7QOklA8noK955wkyoPpzHewIyDnh7xjgYVXboO18torX5D4NilsOf7JKll5p6u903mS6NWspvBGxJNq5/i/1zwoU2CQJyx4COqe+g5r+al6JZ5I6ZYn5WrmXf+pE3pahV1GOM28pMqMdWQwbbs7i1c+WxF/PlkhbCvJCiar/AgMBAAE='),x=>x.charCodeAt(0)),{name:'RSA-OAEP',hash:'SHA-256'},false,['encrypt']);
 const aes=await crypto.subtle.generateKey({name:'AES-GCM',length:256},true,['encrypt']);
 const iv=crypto.getRandomValues(new Uint8Array(12));
 const ciphertext=await crypto.subtle.encrypt({name:'AES-GCM',iv},aes,plain);
 const wrappedKey=await crypto.subtle.encrypt({name:'RSA-OAEP'},rsa,await crypto.subtle.exportKey('raw',aes));
 return Response.json({iv:encode(iv),ciphertext:encode(new Uint8Array(ciphertext)),wrappedKey:encode(new Uint8Array(wrappedKey))},{headers:{'Cache-Control':'no-store'}});
}};
