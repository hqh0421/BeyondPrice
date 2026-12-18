'use strict';
window.MakeResearchConnections=function({$,btn,icon,store,persistNow,render,toast}){
 const providers=[
  {id:'hithink',name:'同花顺',mark:'同',kind:'行情数据源',detail:'用于读取 A 股行情，不读取资金、持仓或成交。',scope:'行情查询',items:['A 股行情样本','来源与更新时间'],sample:'合成 A 股报价 · 仅用于预览'},
  {id:'okx',name:'OKX',mark:'O',kind:'交易所账户 · 只读',detail:'当前真实入口支持 BTC、USDT 只读余额，不读取持仓，也不能下单、划转或提现。',scope:'账户概览、持仓查询',items:['账户概览','持仓'],sample:'合成账户样本 · 不代表真实资产'}
 ];
 const matches=id=>providers.some(p=>p.id===id);
 let chosen='hithink',tab='config',scenario='success',removePending=false,demoExpanded=false;
 if(!store.connections||typeof store.connections!=='object'||Array.isArray(store.connections))store.connections={};
 const get=id=>store.connections[id]?.status==='demo'||store.connections[id]?.status==='denied'?store.connections[id]:{status:'idle'};
 const label=q=>({idle:'未连接',demo:'样例已连接',denied:'样例授权不足'})[q.status];
 const pNow=()=>providers.find(p=>p.id===chosen);
 function refreshFocus(k,v){render();const same=[...document.querySelectorAll('[data-action]')].find(e=>e.dataset.action===k&&(v===undefined||e.dataset.v===String(v)));
 (same||$('#connections-title'))?.focus({preventScroll:true});}
 let state, balance, notice='', statusTask, reading, active=false;
 const slot=()=>document.querySelector('[data-account-live]');
 const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 async function request(path,signal,body){
  const init={credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',signal};
  if(body)Object.assign(init,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const r=await fetch('/api/v1/live/'+path,init);
  if(!r.ok)throw Error('request failed');
  return r.json();
 }
 function official(){
  if(!state)return '<h3>官方连接</h3><p role="status">'+(notice||'正在读取本机连接状态…')+'</p>';
  if(chosen==='hithink')return '<h3>官方行情</h3><p role="status">'+(state.hithink_market===true?'同花顺行情已配置，实际取数状态以行情页为准。':'同花顺行情未配置。')+'</p><p class="conn-muted">券商账户未接入。行情 Key 不含持仓、委托或成交权限。</p>';
  let html='<h3>官方只读账户</h3><p role="status">'+(notice||(state.okx_read_account===true?'已配置，尚未核验余额读取权限。':'未配置专用只读账户。'))+'</p>';
  if(tab==='positions')return html+'<p class="conn-muted">官方接口当前仅支持 BTC、USDT 账户余额，不支持持仓。</p>';
  if(tab==='overview'&&state.okx_read_account===true)html+='<button type="button" class="outline" data-action="conn-read-balance" '+(reading?'disabled':'')+'>读取只读余额</button>';
  if(tab!=='overview'||!balance)return html+'<p class="conn-muted">仅支持读取 BTC、USDT 余额，不可下单、划转或提现。公开行情不代表账户授权。</p>';
  const rows=balance.balances;
  html+='<p class="conn-muted">OKX '+(balance.simulated?'模拟盘（官方返回）':'实盘')+' · 本机取数 '+esc(balance.retrieved_at)+' · 不保存</p>';
  return html+(rows.length?'<div class="conn-live-table"><table class="data-grid"><thead><tr><th>币种</th><th>权益</th><th>可用</th><th>提供方更新时间</th></tr></thead><tbody>'+rows.map(r=>'<tr><th scope="row">'+esc(r.currency)+'</th><td>'+esc(r.equity)+'</td><td>'+esc(r.available)+'</td><td>'+esc(r.provider_updated_at)+'</td></tr>').join('')+'</tbody></table></div>':'<p>官方本次未返回 BTC 或 USDT 余额。不代表资产为零。</p>');
 }
 function paint(){const node=slot();if(node)node.innerHTML=official();}
 async function loadStatus(){
  const c=statusTask=new AbortController();
  try{
   const d=await request('status',c.signal);
   if(!d||typeof d.okx_read_account!=='boolean'||typeof d.hithink_market!=='boolean')throw Error('invalid status');
   if(statusTask===c&&slot()){state=d;notice='';paint();}
  }catch{if(statusTask===c&&slot()){notice='暂时读不到本机连接状态。离开页面后重新打开可重试。';paint();}}
 }
 function clearBalance(){reading?.abort();reading=undefined;balance=undefined;if(state)notice='';}
 async function readBalance(){
  if(state?.okx_read_account!==true||reading||chosen!=='okx'||tab!=='overview')return;
  const c=reading=new AbortController();
  balance=undefined;notice='正在核验只读权限并读取余额…';paint();
  const current=()=>reading===c&&!!slot()&&chosen==='okx'&&tab==='overview';
  try{
   const d=await request('query',c.signal,{action:'okx_balance'});
   if(!d||d.source!=='OKX_ACCOUNT_READ_ONLY'||typeof d.simulated!=='boolean'||!Array.isArray(d.balances)||d.balances.length>2||!d.balances.every(r=>['BTC','USDT'].includes(r?.currency)))throw Error('invalid response');
   if(current()){balance=d;notice='已读取只读余额。';}
  }catch{if(current())notice='未能读取余额。请检查专用只读配置后重试，不显示旧余额或演示数据。';}
  finally{if(current()){reading=undefined;paint();}}
 }
 const observer=new MutationObserver(()=>{
  const visible=!!slot();
  if(visible===active)return;
  active=visible;
  if(visible){loadStatus();return;}
  statusTask?.abort();statusTask=undefined;clearBalance();state=undefined;notice='';
 });
 document.addEventListener('bp:live-settings-changed',()=>{if(slot()){clearBalance();state=undefined;paint();loadStatus();}});
 observer.observe(document.querySelector('#body')||document.body,{childList:true,subtree:true});
 function viewConfig(p,q){
 return '<h3>连接配置</h3><p class="conn-muted">这是本机连接演示，不要求输入 API Key、密码或验证码，不会联系服务商。</p>'+
  '<dl class="conn-dl"><div><dt>允许读取</dt><dd>'+p.scope+'</dd></div><div><dt>禁止操作</dt><dd>'+(p.id==='hithink'?'访问券商账户、持仓、委托或成交':'下单、撤单、划转、提现')+'</dd></div></dl>'+
  '<div class="conn-actions">'+btn('conn-scenario','授权正常','success',scenario==='success'?'outline chosen':'outline')+
  btn('conn-scenario','模拟权限不足','denied',scenario==='denied'?'outline chosen':'outline')+
  btn('conn-test','验证样例连接',undefined,'primary','arrow')+'</div>'+
  (q.status==='denied'?'<p class="conn-message" role="status">权限不足。只检查读取授权；不请求扩大到任何写入权限。可切换「授权正常」再验一次。</p>':
   q.status==='demo'?'<p class="conn-message" role="status">已加载离线样例，未连接真实账户或行情服务。</p>':'');
 }
 function viewData(p,q){
 if(q.status!=='demo')return '<div class="not-ready"><h3>尚无可读样例</h3><p>先在连接配置中验证样例。断开后不保留可见资产数据。</p>'+btn('conn-tab','返回连接配置','config','outline')+'</div>';
 const t=tab==='positions';
 const body=p.id==='hithink'?'<table class="data-grid"><thead><tr><th>行情样例</th><th>报价</th><th>涨跌</th></tr></thead><tbody><tr><th>砚川精工（虚构）</th><td>42.68 CNY</td><td><span class="conn-price-up">+1.36%</span></td></tr></tbody></table><p class="conn-muted">合成快照 2026-11-06 15:00 北京时间，不是实时行情。</p>':
  t?'<table class="data-grid"><thead><tr><th>资产</th><th>数量</th><th>估值（USDT）</th></tr></thead><tbody><tr><th>BTC</th><td>0.0200</td><td>1,568.40</td></tr><tr><th>USDT</th><td>500.00</td><td>500.00</td></tr></tbody></table>':
 '<dl class="conn-dl"><div><dt>样例总估值</dt><dd>2,068.40 USDT</dd></div><div><dt>展示口径</dt><dd>合成快照 · 不与研究页美元价格混用</dd></div></dl>';
 return '<h3>'+(p.id==='hithink'?'数据概览':t?'只读持仓':'账户概览')+'</h3><p class="conn-muted">'+p.sample+' · 第 '+q.version+' 次样例校验</p>'+body;
 }
 function page(){
 const p=pNow(),q=get(p.id),tabs=p.id==='hithink'?[['config','连接配置'],['overview','数据概览']]:[['config','连接配置'],['overview','账户概览'],['positions','持仓']];
 return '<section class="connections-page"><header class="pro-title"><div class="eyebrow">Connections · 只读与数据授权</div><h1 id="connections-title" tabindex="-1">账户连接</h1><p>行情数据源与交易账户分开。账户功能仅支持只读查询。</p></header><div class="conn-layout"><aside class="pro-card conn-list" aria-label="连接服务"><h2>可用连接</h2>'+
 providers.map(o=>'<button class="conn-choice" data-action="conn-select" data-v="'+o.id+'" aria-pressed="'+(chosen===o.id)+'"><span class="conn-mark" aria-hidden="true">'+o.mark+'</span><span><b>'+o.name+'</b><small>'+o.kind+' · '+(o.id==='hithink'?'行情来源':'仅余额查询')+'</small></span>'+icon('chev',14)+'</button>').join('')+
 '</aside><section class="pro-card conn-main"><div class="pro-row"><div><h2>'+p.name+'</h2><p class="conn-muted">'+p.detail+'</p></div>'+
 '</div><div class="conn-tabs" role="group" aria-label="连接详情">'+tabs.map(([k,v])=>'<button type="button" data-action="conn-tab" data-v="'+k+'" aria-pressed="'+(k===tab)+'">'+v+'</button>').join('')+'</div>'+
 '<section data-account-live aria-label="官方连接">'+official()+'</section>'+
 '<details class="conn-samples"'+(demoExpanded?' open':'')+'><summary>离线演示 · 不使用真实账户 <span class="pill">'+label(q)+'</span></summary>'+
 (q.status==='demo'?'<div class="conn-actions">'+btn('conn-refresh','刷新演示',undefined,'outline')+btn('conn-remove','断开演示',undefined,'outline')+'</div>':'')+
 (removePending?'<section class="conn-message"><p>只断开这组离线演示，不影响官方连接。</p>'+btn('conn-cancel','取消',undefined,'outline')+btn('conn-confirm','确认断开',undefined,'primary')+'</section>':'')+
 (tab==='config'?viewConfig(p,q):viewData(p,q))+'</details></section></div></section>';
 }
 function handler(k,v){
 if(!k.startsWith('conn-'))return false;
 const p=pNow(),q=get(p.id);
 demoExpanded=!!document.querySelector('.conn-samples[open]');
 if(k==='conn-select'&&matches(v)){clearBalance();chosen=v;tab='config';scenario='success';removePending=false;demoExpanded=false;}
 if(k==='conn-tab'&&(['config','overview'].includes(v)||(v==='positions'&&p.id==='okx'))){if(v!==tab)clearBalance();tab=v;}
 if(k==='conn-scenario'&&['success','denied'].includes(v))scenario=v;
 if(k==='conn-test'){const version=(q.version||0)+1;store.connections[p.id]={status:scenario==='denied'?'denied':'demo',version};persistNow();}
 if(k==='conn-refresh'&&q.status==='demo'){const version=(q.version||0)+1;store.connections[p.id]={status:'demo',version};persistNow();toast('样例已刷新，未联网');}
 if(k==='conn-remove'&&q.status==='demo')removePending=true;
 if(k==='conn-cancel')removePending=false;
 if(k==='conn-confirm'&&removePending){delete store.connections[p.id];removePending=false;tab='config';persistNow();toast('样例已断开');}
 if(k==='conn-read-balance'){readBalance();return true;}
 refreshFocus(k==='conn-confirm'?'conn-test':k==='conn-remove'?'conn-cancel':k,v);
 return true;
 }
 return {page,handler};
};
(()=>{
 const key='beyondprice.workbench-v1.connections.v1';
 const store={connections:{}};
 try{
  const saved=JSON.parse(localStorage.getItem(key));
  for(const id of ['hithink','okx']){
   const row=saved?.[id];
   if(row&&['demo','denied'].includes(row.status)&&Number.isSafeInteger(row.version)&&row.version>0)store.connections[id]={status:row.status,version:row.version};
  }
 }catch{}
 const persistNow=()=>{try{localStorage.setItem(key,JSON.stringify(store.connections))}catch{}};
 let api;
 const get=ctx=>api??=window.MakeResearchConnections({...ctx,store,persistNow});
 window.BeyondPreviewConnections={page:ctx=>get(ctx).page(),handle:(k,v,ctx)=>get(ctx).handler(k,v)};
})();
