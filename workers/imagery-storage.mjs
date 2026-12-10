// Isolate high-volume imagery analysis from the shared member/place KV budget.
export class ImageryAnalysisStore {
  constructor(state){this.storage=state.storage;}
  async fetch(req){
    const {op,key,value,ttl,prefix='',limit=100}=await req.json();
    if(op==='get'){
      const row=await this.storage.get(key);
      return Response.json(row&&(!row.expires||row.expires>Date.now())?row:{missing:true});
    }
    if(op==='put'||op==='delete'){
      await this.storage.put(key,op==='delete'?{deleted:true}:{value,expires:ttl?Date.now()+ttl*1000:0});
      return Response.json({ok:true});
    }
    if(op==='list'){
      const rows=await this.storage.list({prefix});
      return Response.json({keys:[...rows].filter(([,r])=>!r.deleted&&(!r.expires||r.expires>Date.now())).slice(0,limit).map(([name])=>({name}))});
    }
    return new Response('Invalid operation',{status:400});
  }
}
export function imageryStorage(env){
  if(!env.IMAGERY_STORE)return env.PLACES;
  const stub=env.IMAGERY_STORE.get(env.IMAGERY_STORE.idFromName('imagery-v1'));
  async function call(body){const r=await stub.fetch('https://imagery.internal/',{method:'POST',body:JSON.stringify(body)});if(!r.ok)throw Error('Imagery storage unavailable');return r.json();}
  return {
    async get(key,type){const r=await call({op:'get',key});if(r.deleted)return null;if(r.missing)return env.PLACES?.get(key,type)??null;return type==='json'?JSON.parse(r.value):r.value;},
    put:(key,value,options={})=>call({op:'put',key,value,ttl:options.expirationTtl}),
    delete:key=>call({op:'delete',key}),
    async list(options){
      // Existing queue items remain visible after migration; tombstones prevent reuse.
      const fresh=await call({op:'list',...options});
      const old=env.PLACES?await env.PLACES.list(options):{keys:[]};
      const keys=[...new Set([...fresh.keys,...old.keys].map(k=>k.name))];
      const live=await Promise.all(keys.map(async name=>{const r=await call({op:'get',key:name});return !r.deleted?{name}:null;}));
      return {keys:live.filter(Boolean).slice(0,options.limit||100),list_complete:true};
    }
  };
}
