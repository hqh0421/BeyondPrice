'use strict';
/* Local synthetic workflow only. No connectors, exchange or order code. */
((root)=>{
 const LIMIT={versions:24,replays:16,intents:16};
 const PARAMS={window:[5,10,20],days:[30,60,90],fee:[0,10,25]};
 const ASSETS=new Set(['BP01','BTC']);
 const SYNTHETIC_RELEASE='mock-ohlc-v1';
 const eq=(a,b)=>a&&b&&Object.keys(PARAMS).every(k=>a[k]===b[k]);
 const rulesOK=p=>p&&Object.keys(PARAMS).every(k=>PARAMS[k].includes(p[k]));
 const freeze=x=>JSON.parse(JSON.stringify(x));
 const bounded=(v,max)=>typeof v==='string'&&v.length>0&&v.length<=max;
 const moment=v=>bounded(v,30)&&Number.isFinite(Date.parse(v));
 const day=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
 const maxDraw=(rows,k)=>{let peak=100,worst=0;for(const row of rows){peak=Math.max(peak,row[k]);worst=Math.max(worst,1-row[k]/peak);}return worst;};
 const number=v=>typeof v==='number'&&Number.isFinite(v);
 const labelFor=x=>x.window+' 日均线 · '+x.days+' 个合成日 · '+x.fee+' bp';
 function replay(asset,p,bars,dates,clock){
  if(!ASSETS.has(asset)||!rulesOK(p)||!Array.isArray(bars)||bars.length!==p.days||
     !Array.isArray(dates)||dates.length!==bars.length||!dates.every((d,i)=>day(d)&&(i===0||d>dates[i-1]))||
     !bars.every(b=>b&&number(b.o)&&number(b.c)&&b.o>0&&b.c>0))return null;
  const rows=[{t:0,b:100,r:100,held:false}],f=p.fee/1e4;
  let r=100,b=100,on=false,swaps=0;
  for(let i=1;i<bars.length;i++){
   const d=bars[i],y=bars[i-1];
   if(on)r*=d.o/y.c;
   if(i===1)b*=1-f;else b*=d.o/y.c;
   const active=i>=p.window&&y.c>bars.slice(i-p.window,i).reduce((n,q)=>n+q.c,0)/p.window;
   if(active!==on){r*=1-f;swaps++;on=active;}
   if(on)r*=d.c/d.o;
   b*=d.c/d.o;
   if(!number(r)||!number(b))return null;
   rows.push({t:i,b,r,held:on});
  }
  const calculatedAt=clock();
  if(!moment(calculatedAt))return null;
  return {asset,calculatedAt,p:freeze(p),rows,swaps,drawdown:{r:maxDraw(rows,'r'),b:maxDraw(rows,'b')},
   from:dates[0],to:dates.at(-1),release:SYNTHETIC_RELEASE,bars:bars.map((d,i)=>({day:dates[i],o:d.o,c:d.c})),
   synthetic:true,basis:asset==='BTC'?'样例场所 A / BTC-USD 现货':'样例 A 股 / CNY'};
 }
 function shapedResult(z){
  return z&&z.synthetic===true&&z.release===SYNTHETIC_RELEASE&&ASSETS.has(z.asset)&&rulesOK(z.p)&&day(z.from)&&day(z.to)&&moment(z.calculatedAt)&&
   Array.isArray(z.bars)&&z.bars.length===z.p.days&&z.bars.every(row=>row&&day(row.day)&&number(row.o)&&number(row.c)&&row.o>0&&row.c>0)&&
   Array.isArray(z.rows)&&z.rows.length===z.bars.length&&z.rows.every((row,i)=>row&&row.t===i&&number(row.b)&&number(row.r)&&typeof row.held==='boolean')&&
   Number.isSafeInteger(z.swaps)&&number(z.drawdown?.r)&&number(z.drawdown?.b);
 }
 function equivalentReplay(a,b){
  return shapedResult(a)&&shapedResult(b)&&a.asset===b.asset&&eq(a.p,b.p)&&a.release===b.release&&a.from===b.from&&a.to===b.to&&a.basis===b.basis&&
   JSON.stringify(a.bars)===JSON.stringify(b.bars)&&JSON.stringify(a.rows)===JSON.stringify(b.rows)&&
   a.swaps===b.swaps&&a.drawdown.r===b.drawdown.r&&a.drawdown.b===b.drawdown.b;
 }
 function validVersion(v){return v&&/^p-[a-f0-9]{32}$/.test(v.id)&&ASSETS.has(v.asset)&&rulesOK(v.p)&&moment(v.at);}
 function validReplay(r){return r&&/^p-[a-f0-9]{32}$/.test(r.id)&&shapedResult(r.result)&&(r.version===null||/^p-[a-f0-9]{32}$/.test(r.version));}
 function validIntent(r){return r&&/^p-[a-f0-9]{32}$/.test(r.id)&&/^p-[a-f0-9]{32}$/.test(r.replayId)&&/^p-[a-f0-9]{32}$/.test(r.version)&&
   ASSETS.has(r.asset)&&day(r.day)&&number(r.virtualOpen)&&r.virtualOpen>0&&[0,1].includes(r.virtualTarget)&&[0,1].includes(r.virtualPrevious)&&
   moment(r.at)&&['frozen','confirmed','cancelled'].includes(r.phase)&&(r.phase==='frozen'||moment(r.phase==='confirmed'?r.confirmedAt:r.cancelledAt));}
 const defaultId=()=>{const buf=new Uint8Array(16);globalThis.crypto.getRandomValues(buf);return 'p-'+Array.from(buf,x=>x.toString(16).padStart(2,'0')).join('');};
 function ledger(store,persist,{clock=()=>new Date().toISOString(),identify=defaultId}={}){
  if(!store||typeof persist!=='function')throw TypeError('invalid options');
  function read(){
   const raw=store.proLedger;
   const field=(k,allow)=>Array.isArray(raw?.[k])?raw[k].slice(0,LIMIT[k]).filter(allow):[];
   return {versions:field('versions',validVersion),replays:field('replays',validReplay),intents:field('intents',validIntent)};
  }
  function update(k,item,replace=false){
   const original=store.proLedger, next=read();
   if(!replace&&next[k].length>=LIMIT[k])return {code:'limit'};
   if(replace)next[k]=next[k].map(r=>r.id===item.id?freeze(item):r);else next[k].unshift(freeze(item));
   store.proLedger=next;
   let ok=false;try{ok=persist()===true;}catch{}
   if(!ok){if(original===undefined)delete store.proLedger;else store.proLedger=original;return {code:'storage'};}
   return {entry:freeze(item)};
  }
  return {
   versions:asset=>freeze(read().versions.filter(v=>v.asset===asset)),
   replays:asset=>freeze(read().replays.filter(v=>v.result.asset===asset)),
   intents:asset=>freeze(read().intents.filter(v=>v.asset===asset)),
   freezeRule(asset,p){
    if(!ASSETS.has(asset)||!rulesOK(p))return {code:'invalid'};
    const versions=read().versions.filter(v=>v.asset===asset);
    if(versions[0]&&eq(versions[0].p,p))return {entry:freeze(versions[0]),reused:true};
    return update('versions',{id:identify(),asset,p:freeze(p),at:clock()});
   },
   saveReplay(result){
    if(!shapedResult(result))return {code:'invalid'};
    const state=read(),version=state.versions.find(v=>v.asset===result.asset&&eq(v.p,result.p))?.id??null;
    const previous=state.replays.find(v=>v.version===version&&equivalentReplay(v.result,result));
    if(previous)return {entry:freeze(previous),reused:true};
    return update('replays',{id:identify(),version,result:freeze(result)});
   },
   verifyReplay(asset,id){
    const saved=read().replays.find(v=>v.id===id&&v.result.asset===asset);
    if(!saved)return {code:'missing'};
    const r=saved.result, again=replay(asset,r.p,r.bars.map(({o,c})=>({o,c})),r.bars.map(x=>x.day),()=>r.calculatedAt);
    return again&&equivalentReplay(r,again)?{entry:freeze(saved)}:{code:'changed'};
   },
   plan(asset,replayId){
    const verified=this.verifyReplay(asset,replayId);
    if(!verified.entry)return verified;
    const {version,result}=verified.entry,state=read();
    if(!version||!state.versions.some(v=>v.id===version&&v.asset===asset&&eq(v.p,result.p)))return {code:'version'};
    const previous=state.intents.find(x=>x.replayId===replayId&&x.version===version&&x.asset===asset&&x.phase!=='cancelled');
    if(previous)return {entry:freeze(previous),reused:true};
    return update('intents',{id:identify(),version,replayId,asset,day:result.to,virtualOpen:result.bars.at(-1).o,
      virtualTarget:Number(result.rows.at(-1).held),virtualPrevious:Number(result.rows.at(-2).held),phase:'frozen',at:clock()});
   },
   cancel(asset,id){
    const current=read().intents.find(r=>r.id===id&&r.asset===asset);
    if(!current)return {code:'missing'};
    if(current.phase==='cancelled')return {entry:freeze(current),reused:true};
    if(current.phase==='confirmed')return {code:'terminal'};
    return update('intents',{...current,phase:'cancelled',cancelledAt:clock()},true);
   },
   confirm(asset,id){
    const current=read().intents.find(r=>r.id===id&&r.asset===asset);
    if(!current)return {code:'missing'};
    if(current.phase==='confirmed')return {entry:freeze(current),reused:true};
    if(current.phase==='cancelled')return {code:'terminal'};
    const tested=this.verifyReplay(asset,current.replayId);
    if(!tested.entry||tested.entry.version!==current.version)return {code:'version'};
    const r=tested.entry.result;
    if(current.day!==r.to||current.virtualTarget!==Number(r.rows.at(-1).held)||current.virtualPrevious!==Number(r.rows.at(-2).held)||
       current.virtualOpen!==r.bars.at(-1).o)return {code:'changed'};
    if(!read().versions.some(x=>x.id===current.version&&x.asset===asset&&eq(x.p,r.p)))return {code:'version'};
    return update('intents',{...current,phase:'confirmed',confirmedAt:clock()},true);
   }
  };
 }
 root.BeyondProTools=Object.freeze({replay,ledger,eq,labelFor});
})(globalThis);
