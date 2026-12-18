'use strict';
window.MakeResearchConnections=function({body}){
 const options=[{id:'hithink',title:'同花顺',mark:'同',desc:'A 股官方行情'},{id:'okx',title:'OKX',mark:'O',desc:'只读账户余额'}];
 const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let chosen='hithink', state=null, balance=null, notice='', statusTask=null, readTask=null;
 const slot=()=>body.querySelector('[data-account-live]');
 function cancel(){statusTask?.abort();readTask?.abort();statusTask=readTask=null;state=balance=null;notice='';}
 async function query(path,signal,payload){
  const r=await fetch('/api/v1/live/'+path,{credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',signal,...(payload?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}:{})});
  if(!r.ok)throw Error();return r.json();
 }
 function paint(){
  const out=slot();if(!out)return;
  const isStock=chosen==='hithink';
  let html='<h3>'+(isStock?'行情与券商账户':'BTC / USDT 余额')+'</h3><p role="status">'+esc(notice||(!state?'正在读取配置状态…':isStock?(state.hithink_market?'行情已配置；能否取数以行情页为准。':'未配置行情密钥。'):(state.okx_read_account?'只读配置已加载，尚未验证。':'尚未配置实盘只读密钥。')))+'</p>';
  html+='<p class="conn-muted">'+(isStock?'同花顺行情密钥不能读取券商资金、持仓或成交。券商账户目前未接入。':'仅在你主动读取时查询余额，不读取持仓，也不下单、转账或提现。')+'</p>';
  html+='<div class="conn-actions"><button type="button" class="outline" data-page="preferences">打开数据设置</button>';
  if(!isStock&&state?.okx_read_account)html+='<button type="button" class="primary" data-conn-read '+(readTask?'disabled':'')+'>读取只读余额</button>';
  html+='</div>';
  if(balance){
   const rows=balance.balances;
   html+='<p class="conn-muted">OKX 实盘 · 读取于 '+esc(balance.retrieved_at)+'</p>';
   html+=rows.length?'<div class="conn-live-table"><table class="data-grid"><thead><tr><th scope="col">币种</th><th scope="col">权益</th><th scope="col">可用</th><th scope="col">提供者更新时间</th></tr></thead><tbody>'+rows.map(r=>'<tr><th scope="row">'+esc(r.currency)+'</th><td>'+esc(r.equity)+'</td><td>'+esc(r.available)+'</td><td>'+esc(r.provider_updated_at)+'</td></tr>').join('')+'</tbody></table></div>':'<p>接口未返回 BTC 或 USDT 余额。不等于资产为零。</p>';
  }
  out.innerHTML=html;
 }
 async function load(){
  statusTask?.abort();const c=statusTask=new AbortController();
  try{
   const d=await query('status',c.signal);
   if(!d||typeof d.okx_read_account!=='boolean'||typeof d.hithink_market!=='boolean')throw Error();
   if(c===statusTask&&slot()){state=d;notice='';paint();}
  }catch{if(c===statusTask&&slot()){notice='暂时读不到配置状态。';paint();}}
 }
 async function read(){
  if(readTask||chosen!=='okx'||state?.okx_read_account!==true)return;
  const c=readTask=new AbortController();balance=null;notice='正在核验只读权限并读取余额…';paint();
  const current=()=>c===readTask&&slot()&&chosen==='okx';
  try{
   const d=await query('query',c.signal,{action:'okx_balance'});
   if(!d||d.source!=='OKX_ACCOUNT_READ_ONLY'||d.simulated!==false||!Array.isArray(d.balances)||d.balances.length>2||!d.balances.every(r=>['BTC','USDT'].includes(r?.currency)))throw Error();
   if(current()){balance=d;notice='已读取只读余额。';}
  }catch{if(current())notice='无法读取真实余额。请检查只读账户配置和网络。';}
  finally{if(current()){readTask=null;paint();slot()?.querySelector('[data-conn-read]')?.focus({preventScroll:true});}}
 }
 function draw(){
  body.innerHTML='<section class="connections-page"><header class="pro-title"><p class="eyebrow">只读数据与授权</p><h1>账户连接</h1><p>行情数据源与交易账户分开配置。</p></header><div class="conn-layout"><aside class="pro-card conn-list" aria-label="连接服务"><h2>服务提供商</h2>'+options.map(x=>'<button type="button" class="conn-choice" data-conn-provider="'+x.id+'" aria-pressed="'+(chosen===x.id)+'"><span class="conn-mark" aria-hidden="true">'+x.mark+'</span><span><b>'+x.title+'</b><small>'+x.desc+'</small></span></button>').join('')+'</aside><section class="pro-card conn-main"><h2>'+options.find(x=>x.id===chosen).title+'</h2><section data-account-live aria-label="官方连接"></section></section></div></section>';
  paint();if(!state&&!statusTask)void load();
 }
 body.addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b||!slot())return;
  if(b.dataset.connProvider&&options.some(x=>x.id===b.dataset.connProvider)&&chosen!==b.dataset.connProvider){
   readTask?.abort();readTask=null;balance=null;notice='';chosen=b.dataset.connProvider;draw();body.querySelector('[data-conn-provider="'+chosen+'"]')?.focus();
  }else if(b.hasAttribute('data-conn-read'))void read();
 });
 new MutationObserver(()=>{if(!slot()&&(statusTask||readTask||state))cancel();}).observe(body,{childList:true,subtree:true});
 document.addEventListener('bp:live-settings-changed',()=>{if(slot()){cancel();paint();void load();}});
 return {draw};
};
