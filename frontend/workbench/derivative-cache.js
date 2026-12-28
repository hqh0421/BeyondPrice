"use strict";
// Fixed local cache only; no direct provider invocation. A visible consumer owns
// one bounded lease; page exits release that lease, and server expiry is the fallback.
window.MakeDerivativeCache=function({visible,update,fetcher=fetch,clock=Date.now,schedule=setTimeout,cancel=clearTimeout,
 newId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("")}){
 const section='btc_derivatives', states=new Set(['disabled','paused','waiting','loading','failed','stale','snapshot']);
 let active=false,epoch=0,timer=null,request=null,lease=null,renewed=0;
 const options={mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error'};
 const headers={'X-BP-Local':'1'};
 function post(owner,on,signal){
  return fetcher('/api/v1/market-cache-interest',{...options,method:'POST',headers:{...headers,'Content-Type':'application/json'},
   body:JSON.stringify({section,lease_id:owner.id,generation:owner.generation,active:on}),...(on?{signal}:{keepalive:true})});
 }
 function release(owner){if(owner)void post(owner,false).catch(()=>{});}
 function pause(){
  if(!active&&!request&&!lease)return;
  active=false;epoch++;cancel(timer);timer=null;request?.abort();request=null;
  release(lease);lease=null;renewed=0;update({state:'waiting',data:null});
 }
 function next(){cancel(timer);timer=null;if(active&&visible())timer=schedule(cycle,5000);}
 function validEntry(payload){
  if(!payload||payload.version!==1||!Number.isSafeInteger(payload.generation)||payload.generation<0)throw Error();
  const entry=payload.entries?.[section];
  if(!entry||!states.has(entry.state))throw Error();
  if(entry.data!==null){
   const d=entry.data;
   if(!d||d.synthetic!==false||d.source!=='OKX_PUBLIC'||d.venue!=='OKX'||d.product!=='SWAP'||d.instrument!=='BTC-USDT-SWAP'
    ||!Number.isFinite(Date.parse(d.retrieved_at))||!d.open_interest||!d.funding)throw Error();
  }
  if(['disabled','waiting','loading'].includes(entry.state)&&entry.data!==null)throw Error();
  return entry;
 }
 async function cycle(){
  if(!active||!visible()){pause();return;}
  if(request)return;
  cancel(timer);timer=null;
  const version=epoch,ctl=new AbortController();request=ctl;
  const deadline=schedule(()=>ctl.abort(),8000);
  const current=()=>active&&visible()&&version===epoch&&!ctl.signal.aborted;
  try{
   const r=await fetcher('/api/v1/market-cache',{...options,headers,signal:ctl.signal});
   if(!r.ok)throw Error();
   const payload=await r.json(), entry=validEntry(payload);
   if(!current())return;
   if(lease&&lease.generation!==payload.generation){release(lease);lease=null;renewed=0;}
   if(['disabled','paused'].includes(entry.state)){
    release(lease);lease=null;renewed=0;update({state:entry.state,data:null});return;
   }
   if(!lease){const id=newId();if(!/^[a-f0-9]{32}$/.test(id))throw Error();lease={id,generation:payload.generation};renewed=0;}
   if(renewed===0||clock()-renewed>=30000){
    const owner=lease;
    const response=await post(owner,true,ctl.signal);
    if(!response.ok)throw Error();
    const ack=await response.json();
    if(!current()){release(owner);return;}
    if(!ack||ack.accepted!==true){release(owner);lease=null;renewed=0;update({state:'waiting',data:null});return;}
    renewed=clock();
   }
   update(entry);
  }catch{
   // If local authorization/state cannot be rechecked, do not expose old values
   // in the browser. Provider failures still arrive as explicit server cached state.
   if(active&&visible()&&version===epoch)update({state:'failed',data:null});
  }finally{
   cancel(deadline);
   if(request===ctl){request=null;next();}
  }
 }
 function scan(){if(!visible()){pause();return;}if(!active){active=true;void cycle();}}
 function refresh(){if(!visible()){pause();return;}if(!active){scan();return;}void cycle();}
 return {scan,pause,refresh,busy:()=>!!request};
};
