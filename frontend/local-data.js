import {txt} from './view.js';

const ROOT = '/api/v1/local-data';
const MAX_UPLOAD = 128 * 1024;
const HASH = /^[a-f0-9]{64}$/;
const TRUST = 'USER_SUPPLIED_UNVERIFIED';
const pathFor = id => '/packages/'+encodeURIComponent(id);
const market = v => ({CN_A:'A 股',BTC:'加密货币 · BTC 现货'})[v] || '';
const okId = s => typeof s==='string' && /^[A-Za-z0-9._:-]{1,96}$/.test(s);
const display = x => typeof x==='string'||typeof x==='number' ? txt(x) : '';
const labelValue = (label,value) => value===''?'':`<div class="kv"><dt>${label}</dt><dd>${value}</dd></div>`;
const isSummary = v => v?.trust===TRUST&&HASH.test(v.pack_hash??'')&&market(v.market)&&typeof v.symbol==='string';
const isReport = v => isSummary(v)&&HASH.test(v.preview_sha256??'')&&Array.isArray(v.summary)&&Array.isArray(v.limitations)&&Array.isArray(v.evidence);

async function api(path, signal, json) {
 const hasBody=json!==undefined;
 const opt={mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal};
 if(hasBody){opt.method='POST';opt.headers={'Content-Type':'application/json'};opt.body=JSON.stringify(json);}
 const response=await fetch(ROOT+path,opt);
 const body=await response.json().catch(()=>null);
 if(!response.ok||body===null){
  const msg=typeof body?.message==='string'?body.message.slice(0,160):'暂未能读取本机资料服务。';
  throw new Error(msg);
 }
 return body;
}
function previewMarkup(r) {
 const list=(rows,body)=>rows.slice(0,30).map(body).join('');
 return `<div class="local-data-result">
 <header><strong>${txt(market(r.market))} · ${txt(r.symbol)}</strong><span class="tag">本机导入 · 未经外源核验</span></header>
 <dl>${labelValue('场所',display(r.venue))}${labelValue('币种',display(r.currency))}${labelValue('资料截至',display(r.as_of))}</dl>
 ${r.summary.length?`<section><h3>能从这份资料确认什么</h3><dl>${list(r.summary,x=>x&&typeof x.label==='string'?labelValue(txt(x.label),display(x.value)):'')}</dl></section>`:''}
 ${r.limitations.length?`<section><h3>还不能确认什么</h3><ul>${list(r.limitations,x=>typeof x==='string'?'<li>'+txt(x)+'</li>':'')}</ul></section>`:''}
 ${r.evidence.length?`<section><h3>查看依据</h3>${list(r.evidence,x=>x&&typeof x.label==='string'?`<details><summary>${txt(x.label)}${x.locator?' · '+display(x.locator):''}</summary><p>${display(x.excerpt)}</p></details>`:'')}</section>`:''}
 <details class="local-data-hash"><summary>资料指纹</summary><code>${txt(r.pack_hash)}</code></details>
 </div>`;
}

export function mountLocalData(){
 if(document.getElementById('local-data-dialog'))return;
 const dialog=document.createElement('dialog');
 dialog.id='local-data-dialog';dialog.setAttribute('aria-labelledby','local-data-title');
 dialog.innerHTML=`<div class="local-data-head"><div><h2 id="local-data-title">本机资料</h2><p>只选你拥有或获授权的资料。文件不会上传到外部，也不会核验真实性。</p></div><button type="button" data-local-action="close" aria-label="关闭本机资料">×</button></div>
 <div class="local-data-body">
 <details><summary>查看资料包格式</summary><p class="muted">一份 JSON 只填一个市场、标的及场所。已有资料可按模板整理；示例数值不是真实行情。</p><div class="local-data-templates"><button type="button" class="outline" data-local-action="sample-cn">下载 A 股模板</button><button type="button" class="outline" data-local-action="sample-btc">下载 BTC 模板</button></div></details>
 <label><input id="local-data-rights" type="checkbox"> 我拥有或获授权在本机使用这份资料</label>
 <label for="local-data-file">选择资料包（JSON）</label><input id="local-data-file" type="file" accept=".json,application/json" disabled>
 <p class="muted">先预览再保存。资料包错误时不会修改历史，也不会混入合成样本。</p>
 <p role="status" id="local-data-status" class="local-data-status"></p><div id="local-data-preview"></div>
 <button type="button" data-local-action="save" class="outline" disabled>保存本次资料</button>
 <section class="local-data-history"><h3>已保存的本机资料</h3><div id="local-data-history"></div></section></div>`;
 document.body.append(dialog);
 const file=dialog.querySelector('#local-data-file'), rights=dialog.querySelector('#local-data-rights'), preview=dialog.querySelector('#local-data-preview');
 const status=dialog.querySelector('#local-data-status'), save=dialog.querySelector('[data-local-action=save]');
 const history=dialog.querySelector('#local-data-history');
 let flow=null, historyFlow=null, raw=null, current=null, writing=false, opener=null;
 function reset(){
  flow?.abort();historyFlow?.abort();flow=historyFlow=null;
  file.value='';file.disabled=true;rights.checked=false;rights.disabled=false;raw=current=null;writing=false;save.disabled=true;
  preview.replaceChildren();history.replaceChildren();status.textContent='';
 }
 function setStatus(s) {status.textContent=s;}
 async function refresh(){
  historyFlow?.abort();const task=new AbortController();historyFlow=task;
  history.textContent='正在读取…';
  try{
   const data=await api('/packages',task.signal);
   if(task!==historyFlow||!dialog.open)return;
   if(!Array.isArray(data.items))throw new Error('本机资料目录格式不正确。');
   const items=data.items.filter(x=>isSummary(x)&&okId(x.receipt));
   history.innerHTML=items.length?items.slice(0,25).map(r=>`<button type="button" class="outline local-data-reopen" data-local-action="reopen" data-receipt="${txt(r.receipt)}">${txt(r.symbol)} · ${txt(market(r.market))}${r.as_of?' · '+display(r.as_of):''}</button>`).join(''):'<p class="muted">还没有已保存资料。</p>';
  }catch(e){if(task===historyFlow&&!task.signal.aborted)history.textContent=e.message||'暂未读取目录。';}
 }
 function newFlow(){
  flow?.abort();flow=new AbortController();const task=flow;
  raw=current=null;save.disabled=true;preview.replaceChildren();return task;
 }
 function render(result){
  if(!isReport(result))throw new Error('来源或报告格式无法确认，未展示。');
  current=result;preview.innerHTML=previewMarkup(result);
 }
 rights.addEventListener('change',()=>{
  file.disabled=!rights.checked;if(!rights.checked){file.value='';newFlow();setStatus('');}
 });
 file.addEventListener('change',async()=>{
  const chosen=file.files?.[0], task=newFlow();
  if(!rights.checked||!chosen){setStatus('');return;}
  if(chosen.size>MAX_UPLOAD){setStatus('文件超过 128 KiB。请缩小单个资料包。');return;}
  try{
   setStatus('正在校验资料…');
   const buffer=await chosen.arrayBuffer();
   if(task!==flow||task.signal.aborted)return;
   let input;
   try{input=new TextDecoder('utf-8',{fatal:true}).decode(buffer);}catch{throw new Error('请把资料包另存为 UTF-8 JSON。');}
   const result=await api('/preview',task.signal,{raw:input,authorized:true});
   if(task!==flow||task.signal.aborted)return;
   render(result);raw=input;save.disabled=false;
   setStatus('预览完成，还没保存。');
  }catch(e){if(task===flow&&!task.signal.aborted)setStatus(e.message||'未能读取资料包。');}
 });
 dialog.addEventListener('click',async e=>{
  const button=e.target.closest('[data-local-action]');if(!button)return;
  const action=button.dataset.localAction;
  if(action==='close'){if(!writing)dialog.close();return;}
  if(writing)return;
  if(action==='sample-cn'||action==='sample-btc'){
   const equity=action==='sample-cn';
   const row={record_id:'demo-v1',supersedes:null,period_end:'2026-09-30',published_at:'2026-10-29T08:00:00Z',available_at:'2026-10-29T08:05:00Z',source_title:'合成示例 · 非实际公告',document_id:'demo',locator:'第 1 页 · 示例行',excerpt:'模板示例，不是真实披露。',net_profit_cny:'1000',operating_cash_flow_cny:'800'};
   const bar={start_at:'2026-12-16T00:00:00Z',end_at:'2026-12-16T01:00:00Z',available_at:'2026-12-16T01:02:00Z',closed:true,open:'40',high:'42',low:'39',close:'41',volume_btc:'10'};
   const sample={schema_version:1,market:equity?'CN_A':'BTC',symbol:equity?'999999.SH':'BTC-USDT',venue:equity?'XSHG':'EXAMPLE',currency:equity?'CNY':'USDT',rows:[equity?row:bar]};
   const url=URL.createObjectURL(new Blob([JSON.stringify(sample,null,2)+'\n'],{type:'application/json'}));
   const link=document.createElement('a');link.href=url;link.download=equity?'beyondprice-ashare-example.json':'beyondprice-btc-example.json';link.click();
   setTimeout(()=>URL.revokeObjectURL(url),1000);return;
  }
  if(action==='reopen'&&okId(button.dataset.receipt)){
   const task=newFlow();file.value='';setStatus('正在读取已保存的资料…');
   try{
    const result=await api(pathFor(button.dataset.receipt),task.signal);
    if(task===flow&&!task.signal.aborted){render(result);setStatus('已打开原资料，不会用新文件替换。');}
   }catch(e){if(task===flow&&!task.signal.aborted)setStatus(e.message||'暂未打开资料。');}
  }else if(action==='save'&&rights.checked&&raw!==null&&current&&flow){
   const task=flow;writing=true;file.disabled=true;rights.disabled=true;save.disabled=true;setStatus('正在保存…');
   try{
    const result=await api('/packages',task.signal,{raw,authorized:true,expected_sha256:current.pack_hash,expected_report_sha256:current.preview_sha256});
    if(task!==flow||task.signal.aborted)return;
    if(!okId(result.receipt))throw new Error('未收到保存回执，请从列表核对。');
    raw=null;refresh();
    if(result.reused){
     setStatus('这份资料已保存过，正在读取原报告…');
     const frozen=await api(pathFor(result.receipt),task.signal);
     if(task===flow&&!task.signal.aborted){render(frozen);setStatus('已打开之前保存的原报告，没有重复保存。');}
    }else setStatus('已保存，可在下方重新打开。');
   }catch(e){if(task===flow&&!task.signal.aborted){save.disabled=raw===null;setStatus(e.message||'未收到保存回执，可重试。');}}
   finally{if(task===flow){writing=false;rights.disabled=false;file.disabled=!rights.checked;}}
  }
 });
 dialog.addEventListener('cancel',e=>{if(writing)e.preventDefault();});
 dialog.addEventListener('close',()=>{reset();if(opener?.isConnected)opener.focus();else document.querySelector('[data-action=local-data]')?.focus();});
 document.addEventListener('click',e=>{
  const button=e.target.closest('[data-action=local-data]');
  if(button&&!dialog.open){opener=button;reset();dialog.showModal();rights.focus();refresh();}
 });
}
