'use strict';
window.MakeResearchConnections=function({body}){
 const choices={okx:['OKX','加密货币 · 只读账户','◎'],hithink:['同花顺','A 股 · 数据服务','A']};
 const esc=v=>String(v??'未提供').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let chosen='okx',state=null,balance=null,statusMsg='',balanceMsg='',statusTask=null,readTask=null;
 const slot=()=>body.querySelector('[data-account-live]');
 function cancel(){statusTask?.abort();readTask?.abort();statusTask=readTask=null;state=balance=null;statusMsg=balanceMsg='';}
 async function query(path,signal,payload){
  const r=await fetch('/api/v1/live/'+path,{credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',signal,...(payload?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}:{})});
  if(!r.ok){await r.body?.cancel().catch(()=>{});throw Error(String(r.status));}return r.json();
 }
 const stateLabel=k=>!state?(statusMsg?'状态未知':'读取中'):k==='hithink'?'券商未接入':(state.okx_read_account?(balance?'本次已读取':'已配置，未验证'):'未配置');
 function paint(){
  const out=slot();if(!out)return;const stock=chosen==='hithink',configured=!!state?.okx_read_account;
  body.querySelectorAll('[data-conn-summary]').forEach(el=>el.textContent=stateLabel(el.dataset.connSummary));
  const btn=(target,label)=>'<button type="button" class="outline" data-page="preferences" data-pref-target="'+target+'">'+label+'</button>';
  const next=stock?'同花顺提供行情，不是 A 股资金账户':balance?'本次读取的账户余额':configured?'只读配置已就绪':'先配置 OKX 只读密钥';
  const detail=stock?'可以用行情密钥查询 A 股行情和财报。券商资金、持仓、成交目前均未接入。':balance?'这是一次主动查询的结果，不会自动更新。':configured?'点击后才会核验密钥权限、查询 BTC 与 USDT。仅有配置并不代表已连通。':'行情无需账户。若要查看自己的余额，请使用只读 API Key、Secret Key 和 Passphrase。';
  let html='<div class="conn-meta"><span class="conn-kicker">'+(stock?'A 股 / 数据服务':'加密货币 / 账户授权')+'</span><span class="conn-chip">'+stateLabel(chosen)+'</span></div><h2>'+choices[chosen][0]+'</h2><div class="conn-stage"><h3>'+(!state?'连接状态':next)+'</h3><p>'+(state?detail:esc(statusMsg||'正在读取本机配置，不会访问交易账户。'))+'</p><div class="conn-actions">';
  if(!state){if(!statusTask)html+='<button type="button" class="outline" data-conn-refresh>重新读取状态</button>';}
  else if(stock){html+=btn('hithink',state.hithink_market?'管理行情配置':'配置行情密钥');}
  else{if(configured)html+='<button type="button" class="primary" data-conn-read '+(readTask?'disabled':'')+'>'+(readTask?'正在读取…':balance?'重新读取余额':'读取只读余额')+'</button>';html+=btn('okx_read',configured?'管理只读密钥':'配置只读密钥');}
  html+='</div><p class="conn-status" role="status" aria-live="polite">'+esc(stock?'':balanceMsg)+'</p></div>';
  if(!stock&&balance){
   html+='<div class="conn-results"><div class="conn-result-head"><b>余额明细</b><small>读取于 '+esc(balance.retrieved_at)+'</small></div>';
   html+=balance.balances.length?'<div class="conn-scroll"><table><thead><tr><th scope="col">币种</th><th scope="col">权益</th><th scope="col">可用</th><th scope="col">来源更新时间</th></tr></thead><tbody>'+balance.balances.map(r=>'<tr><th scope="row">'+esc(r.currency)+'</th><td>'+esc(r.equity)+'</td><td>'+esc(r.available)+'</td><td>'+esc(r.provider_updated_at)+'</td></tr>').join('')+'</tbody></table></div>':'<p>本次未返回 BTC 或 USDT 记录。不代表账户资产为零。</p>';html+='</div>';
  }
  html+='<dl class="conn-boundary"><div><dt>'+(stock?'行情密钥':'查询范围')+'</dt><dd>'+(stock?(state?(state.hithink_market?'已配置，未验证':'未配置'):'状态待查'):'BTC、USDT 的权益与可用余额')+'</dd></div><div><dt>'+(stock?'券商账户':'授权边界')+'</dt><dd>'+(stock?'未接入，不展示账户资产':'只读；不下单、转账、提现')+'</dd></div></dl>';
  out.innerHTML=html;
 }
 async function load(){
  statusTask?.abort();const c=statusTask=new AbortController();state=null;statusMsg='';paint();
  try{const d=await query('status',c.signal);if(!d||typeof d.okx_read_account!=='boolean'||typeof d.hithink_market!=='boolean')throw Error();if(c===statusTask&&slot())state=d;}
  catch{if(c===statusTask&&slot())statusMsg='未能读取本机配置。请确认服务正在运行，再试一次。';}
  finally{if(c===statusTask){statusTask=null;paint();}}
 }
 async function read(){
  if(readTask||chosen!=='okx'||state?.okx_read_account!==true)return;
  const c=readTask=new AbortController();balance=null;balanceMsg='正在核验只读权限并读取余额…';paint();
  const current=()=>c===readTask&&slot()&&chosen==='okx';
  try{
   const d=await query('query',c.signal,{action:'okx_balance'});
   if(!d||d.source!=='OKX_ACCOUNT_READ_ONLY'||d.simulated!==false||typeof d.retrieved_at!=='string'||!Array.isArray(d.balances)||d.balances.length>2||!d.balances.every(r=>['BTC','USDT'].includes(r?.currency))||new Set(d.balances.map(r=>r.currency)).size!==d.balances.length)throw Error();
   if(current()){balance=d;balanceMsg='已读取只读余额。';}
  }catch(e){if(current())balanceMsg=e.message==='429'?'读取太频繁，请稍后再试。':'未取得可用的真实余额。请核对站点、只读权限或网络后重试。';}
  finally{if(current()){readTask=null;paint();slot()?.querySelector('[data-conn-read]')?.focus({preventScroll:true});}}
 }
 function draw(){
  body.innerHTML='<section class="connections-page"><header class="pro-title"><p class="eyebrow">价格之外</p><h1 id="page-title">账户连接</h1><p class="sub">管理只读授权，按需查看账户数据。</p></header><div class="conn-layout"><aside class="conn-list" aria-label="连接服务"><h2>连接服务</h2>'+Object.entries(choices).map(([id,[name,role,mark]])=>'<button type="button" class="conn-choice" data-conn-provider="'+id+'" aria-pressed="'+(chosen===id)+'"><span class="conn-mark" aria-hidden="true">'+mark+'</span><span><b>'+name+'</b><small>'+role+'</small><small class="conn-summary" data-conn-summary="'+id+'">状态待查</small></span></button>').join('')+'</aside><section class="conn-main" data-account-live aria-label="服务详情"></section></div></section>';
  paint();if(!state&&!statusTask)void load();
 }
 document.addEventListener('click',e=>{const dest=e.target.closest('[data-account-target]')?.dataset.accountTarget;if(Object.hasOwn(choices,dest))chosen=dest;},true);
 body.addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b||!slot())return;
  if(Object.hasOwn(choices,b.dataset.connProvider)&&chosen!==b.dataset.connProvider){readTask?.abort();readTask=null;balance=null;balanceMsg='';chosen=b.dataset.connProvider;draw();body.querySelector('[data-conn-provider="'+chosen+'"]').focus();}
  else if(b.hasAttribute('data-conn-read'))void read();
  else if(b.hasAttribute('data-conn-refresh'))void load();
 });
 new MutationObserver(()=>{if(!slot()&&(statusTask||readTask||state||statusMsg))cancel();}).observe(body,{childList:true,subtree:true});
 document.addEventListener('bp:live-settings-changed',()=>{if(slot()){cancel();void load();}});
 return {draw};
};
