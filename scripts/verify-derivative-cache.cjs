const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../frontend/workbench/derivative-cache.js'),'utf8');
const ctx={window:{},console,AbortController,fetch:()=>{throw Error('network forbidden')},Date};
vm.createContext(ctx);vm.runInContext(source,ctx);
const make=ctx.window.MakeDerivativeCache;
const key='btc_derivatives';
const data={synthetic:false,source:'OKX_PUBLIC',venue:'OKX',product:'SWAP',instrument:'BTC-USDT-SWAP',retrieved_at:'2026-12-28T00:00:00Z',open_interest:{},funding:{}};
const flush=()=>new Promise(resolve=>setImmediate(resolve));
let pass=0;
async function test(label,fn){await fn();console.log('PASS '+label);pass++}
function fixture(){
 let visible=false,now=1000,gen=0,state='snapshot',payload=data,delayed=null,seq=0;
 const calls=[],updates=[],timers=new Map();
 const cfg={
  visible:()=>visible,update:x=>updates.push(x),clock:()=>now,
  schedule:(fn,delay)=>{const id=++seq;timers.set(id,{fn,delay});return id},cancel:id=>timers.delete(id),
  newId:()=>String(++seq).padStart(32,'0'),
  fetcher:async(url,opt)=>{
   const b=opt.body?JSON.parse(opt.body):null;calls.push({url,body:b,opt});
   if(url.endsWith('-interest'))return {ok:true,json:async()=>({accepted:true,lease_seconds:b.active?75:0})};
   if(delayed)return new Promise(resolve=>{const d=delayed;delayed=null;d(resolve)});
   return {ok:true,json:async()=>({version:1,generation:gen,entries:{[key]:{state,data:payload}}})};
  }
 };
 const client=make(cfg);
 return {client,calls,updates,timers,setVisible:x=>visible=x,setNow:x=>now=x,setEntry:(s,d=data)=>{state=s;payload=d},setGeneration:x=>gen=x,delay:x=>delayed=x};
}
(async()=>{
 await test('invisible default no GET/POST',async()=>{const f=fixture();f.client.scan();await flush();assert.equal(f.calls.length,0)});
 await test('visible fixed lease + local cache only, repeated refresh does not duplicate lease',async()=>{
  const f=fixture();f.setVisible(true);f.client.scan();await flush();
  assert.equal(f.calls.length,2);assert.equal(f.calls[0].url,'/api/v1/market-cache');assert.deepEqual(f.calls[1].body,{section:key,lease_id:f.calls[1].body.lease_id,generation:0,active:true});
  assert.match(f.calls[1].body.lease_id,/^[0-9a-f]{32}$/);assert.equal(f.calls[1].opt.headers['X-BP-Local'],'1');
  f.client.scan();f.client.refresh();await flush();assert.equal(f.calls.filter(x=>x.body?.active===true).length,1);
  f.setNow(32000);f.client.refresh();await flush();assert.equal(f.calls.filter(x=>x.body?.active===true).length,2);
  assert.equal(f.calls.filter(x=>x.body?.active===true)[0].body.lease_id,f.calls.filter(x=>x.body?.active===true)[1].body.lease_id);
  f.setVisible(false);f.client.scan();await flush();assert.equal(f.calls.at(-1).body.active,false);assert.equal(f.timers.size,0);
  assert.ok(f.calls.every(x=>x.url.startsWith('/api/v1/market-cache')&&x.opt.mode==='same-origin'&&x.opt.redirect==='error'));
 });
 await test('disabled/paused reads no active lease and exposes no stale data',async()=>{
  const f=fixture();f.setVisible(true);f.setEntry('disabled',null);f.client.scan();await flush();
  assert.equal(f.calls.length,1);assert.equal(f.updates.at(-1).state,'disabled');
  f.setEntry('snapshot');f.client.refresh();await flush();assert.equal(f.calls.filter(x=>x.body?.active===true).length,1);
  f.setEntry('paused',data);f.client.refresh();await flush();assert.equal(f.updates.at(-1).data,null);assert.equal(f.calls.at(-1).body.active,false);
 });
 await test('generation change releases old owner and starts new generation',async()=>{
  const f=fixture();f.setVisible(true);f.client.scan();await flush();const old=f.calls[1].body.lease_id;
  f.setGeneration(1);f.client.refresh();await flush();
  const requests=f.calls.filter(x=>x.body);
  assert.equal(requests.length,3);assert.equal(requests[1].body.active,false);assert.equal(requests[1].body.lease_id,old);
  assert.equal(requests[2].body.generation,1);assert.notEqual(requests[2].body.lease_id,old);
 });
 await test('late GET after hidden does not issue a lease or publish data',async()=>{
  const f=fixture();let resolve;f.delay(fn=>resolve=fn);f.setVisible(true);f.client.scan();
  f.setVisible(false);f.client.scan();resolve({ok:true,json:async()=>({version:1,generation:0,entries:{[key]:{state:'snapshot',data}}})});
  await flush();assert.equal(f.calls.length,1);assert.equal(f.updates.at(-1).data,null);assert.equal(f.timers.size,0);
 });
 await test('invalid scope or malformed local response hides data, no direct provider call',async()=>{
  const f=fixture();f.setVisible(true);f.setEntry('snapshot',{...data,instrument:'ETH-USDT-SWAP'});f.client.scan();await flush();
  assert.equal(f.calls.length,1);assert.equal(f.updates.at(-1).state,'failed');assert.equal(f.updates.at(-1).data,null);
 });
 await test('server explicit failed cache keeps old receipt without rewriting it',async()=>{
  const f=fixture();f.setVisible(true);f.setEntry('failed');f.client.scan();await flush();
  assert.equal(f.updates.at(-1).state,'failed');assert.equal(f.updates.at(-1).data.retrieved_at,data.retrieved_at);
 });
 console.log('TOTAL '+pass+' PASS, 0 actual network calls (all fetches injected)');
})().catch(e=>{console.error(e);process.exitCode=1});
