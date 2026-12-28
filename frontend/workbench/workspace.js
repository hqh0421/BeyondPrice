// Local workspace data only. Model/provider/account settings must not use this store.
const wp='beyondprice.real-workbench.';
const watchKey=wp+'watch.v1', notesKey=wp+'notes.v1', layoutKey=wp+'preferences.v1', displayKey='beyondprice.display.v1';
const sections=['watch','notes','layout','display'];
const endpoint='/api/v1/workspace';
const ticker=/^\d{6}\.(SH|SZ)$/;
const namesValid=n=>typeof n==='string'&&n.length<=48&&/[\u3400-\u9fff]/u.test(n)&&!/[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f]/u.test(n);
const dflt={language:'zh-CN',zone:'Asia/Shanghai',clock:'h23',chart:'candles',volume:true,turnover:false,ma5:false,ma20:false};
const options={language:['zh-CN','en-US'],zone:['Asia/Shanghai','Asia/Hong_Kong','Asia/Singapore','America/New_York','Europe/London','UTC','local'],clock:['h23','h12'],chart:['candles','line']};
const copy=x=>JSON.parse(JSON.stringify(x));
const read=k=>{try{return JSON.parse(localStorage.getItem(k));}catch{return null;}};
const write=(k,v)=>{try{localStorage.setItem(k,JSON.stringify(v));return true;}catch{return false;}};
const key=s=>'beyondprice.local-workspace.v1.'+s;
const own=s=>{try{return JSON.parse(sessionStorage.getItem(key(s)));}catch{return null;}};
function backup(s,entry){
 if(!write(key(s),entry))return false;
 try{sessionStorage.setItem(key(s),JSON.stringify(entry));}catch{}
 return true;
}
const defaults={watch:{symbols:[],names:{}},notes:[],layout:{tier:'learn'},display:dflt};
function normalize(s,v){
 if(s==='watch'){
  const a=Array.isArray(v?.symbols)?v.symbols:[];
  const symbols=[...new Set(a.filter(x=>typeof x==='string'&&(ticker.test(x)||x==='BTC-USDT')))];
  return {symbols,names:Object.fromEntries(symbols.filter(k=>ticker.test(k)&&namesValid(v?.names?.[k])).map(k=>[k,v.names[k]]))};
 }
 if(s==='notes')return (Array.isArray(v)?v:[]).filter(n=>typeof n?.text==='string'&&n.text.trim()&&n.text.length<=500&&typeof n.time==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$/.test(n.time)&&Number.isFinite(Date.parse(n.time))).slice(0,100).map(({text,time})=>({text,time}));
 if(s==='layout')return {tier:v?.tier==='desk'?'desk':'learn'};
 return Object.fromEntries(Object.entries(dflt).map(([k,d])=>[k,options[k]?(options[k].includes(v?.[k])?v[k]:d):(typeof v?.[k]==='boolean'?v[k]:d)]));
}
function legacy(s){
 if(s==='watch'){const symbols=read(watchKey);return symbols===null?null:{symbols,names:read(watchKey+'.names')};}
 return read(({notes:notesKey,layout:layoutKey,display:displayKey})[s]);
}
function mirror(s,v){
 if(s==='watch'){write(watchKey,v.symbols);write(watchKey+'.names',v.names);}
 else write(({notes:notesKey,layout:layoutKey,display:displayKey})[s],v);
}
const state={};
for(const s of sections){
 const saved=own(s)||read(key(s)), old=legacy(s);
 state[s]=Number.isSafeInteger(saved?.revision)&&saved.revision>=0&&saved.value!==null&&saved.value!==undefined
  ? {revision:saved.revision,value:normalize(s,saved.value),pending:saved.pending===true}
  : {revision:0,value:normalize(s,old),pending:old!==null};
}
const eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
let reachable=false, working=null, failed=null, restoring=false;
const conflicts=new Set();
const status=()=>restoring?'saving':conflicts.size?'conflict':failed||(!reachable?'offline':sections.some(s=>state[s].pending)?'saving':'saved');
function signal(){document.dispatchEvent(new Event('bp:workspace-status'));}
async function request(changes,init=false){
 const opt={mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(init?1300:4200)};
 if(changes)Object.assign(opt,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:1,changes})});
 const r=await fetch(endpoint,opt);
 if(!r.ok)throw Object.assign(Error('workspace'),{status:r.status});
 const o=await r.json();
 if(o?.version!==1||!sections.every(s=>Number.isSafeInteger(o.sections?.[s]?.revision)&&o.sections[s].revision>=0))throw Error('workspace');
 return o.sections;
}
function accept(s,row,force=false){
 const prior=state[s], browser=read(key(s));
 state[s]={revision:row.revision,value:normalize(s,row.value),pending:false};
 try{sessionStorage.removeItem(key(s));}catch{}
 // A second window's unapplied browser draft must survive our successful write.
 if(force||!browser?.pending||eq(browser,prior)||eq(browser.value,state[s].value)){
  write(key(s),state[s]);mirror(s,state[s].value);
 }
}
async function init(){
 try{
  const data=await request(undefined,true);reachable=true;
  for(const s of sections){
   const row=data[s], local=state[s];
   if(local.pending){
    if(eq(local.value,normalize(s,row.value))&&row.revision>0)accept(s,row);
    else if(local.revision!==row.revision)conflicts.add(s);
    else backup(s,local);
   }else if(row.revision>0)accept(s,row);
   else if(local.revision>0)conflicts.add(s); // A replaced empty volume is not an automatic restore.
  }
 }catch{reachable=false;}
}
function pump(force=false){
 if(working||restoring)return working;
 if(!reachable&&!force)return;
 working=(async()=>{
  for(const s of sections){
   while(state[s].pending&&!conflicts.has(s)){
    const sent=state[s];
    try{
     const row=(await request({[s]:{revision:sent.revision,value:sent.value}}))[s];
     reachable=true;failed=null;
     if(state[s]===sent)accept(s,row);
     else{state[s]={...state[s],revision:row.revision};backup(s,state[s]);}
    }catch(e){
     if(e.status===409){conflicts.add(s);break;}
     reachable=e.status===422;failed=e.status===422?'rejected':null;return;
    }
   }
  }
 })().finally(()=>{working=null;signal();});
 signal();return working;
}
function save(s,v){
 if(restoring)return false;
 const value=normalize(s,v), prev=state[s];
 if(eq(value,prev.value))return true;
 const next={revision:prev.revision,value,pending:true};
 if(!backup(s,next))return false;
 state[s]=next;mirror(s,value);signal();
 pump(reachable);
 return true;
}
const exportData=()=>({format:'BeyondPrice local workspace',version:1,sections:Object.fromEntries(sections.map(s=>[s,copy(state[s].value)]))});
async function prepareRestore(raw){
 if(!raw||Object.keys(raw).length!==3||raw.version!==1||raw.format!=='BeyondPrice local workspace'||Object.keys(raw.sections||{}).length!==4||
   !sections.every(s=>raw.sections[s]!==undefined))throw Error('format');
 // Do not project or strip unexpected fields from imports: the server validates the exact input.
 const server=await request();
 return Object.fromEntries(sections.map(s=>[s,{revision:server[s].revision,value:raw.sections[s]}]));
}
async function restore(changes){
 if(working||restoring)throw Error('busy');
 restoring=true;signal();
 try{
  const data=await request(changes);
  for(const s of sections)accept(s,data[s],true);
  conflicts.clear();reachable=true;failed=null;
 }finally{restoring=false;signal();}
}
window.BPWorkspace=Object.freeze({get:s=>copy(state[s].value),save,status,pump,exportData,prepareRestore,restore});
await init();
pump();
for(const file of ['display-preferences.js','page-sections.js','connections.js','hithink-ledger.js','market-chart.js','market-board.js','ai-tools.js','ai-history.js','ai-voice.js','turn-rail.js','ai-research.js','factor-pool.js','derivative-cache.js','inline-market.js','app.js','inline-settings.js','model-settings.js','notification-settings.js','market-alert-settings.js']){
 await import('/workbench/'+file);
}
window.addEventListener('online',()=>pump(true));
