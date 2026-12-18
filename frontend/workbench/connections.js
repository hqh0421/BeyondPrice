'use strict';
window.MakeResearchConnections=function({body}){
 const regions={global:window.BPDisplay.copy('全球站'), 'us-au':window.BPDisplay.copy('美国 / 澳大利亚站'), eea:window.BPDisplay.copy('欧洲经济区站')};
 const t=window.BPDisplay.tr;
 const okxErrors={
 "OKX_ACCOUNT_ENVIRONMENT": [
  "站点或环境不匹配",
  "OKX rejected the site or environment. Use the region where the key was issued and a live key for a live connection."
 ],
 "OKX_ACCOUNT_IP": [
  "IP 未获此 Key 授权。检查 OKX 的绑定设置和本机实际出网 IP。",
  "The outgoing IP is not allowed by this key."
 ],
 "OKX_ACCOUNT_PASSPHRASE": [
  "OKX 拒绝了 Passphrase。请核对创建 API Key 时设置的 Passphrase。",
  "OKX rejected the API passphrase."
 ],
 "OKX_ACCOUNT_KEY": [
  "OKX 不识别此 API Key，或密钥已失效。请核对站点和密钥状态。",
  "OKX did not recognize this key. Check site and key status."
 ],
 "OKX_ACCOUNT_SIGNATURE": [
  "OKX 拒绝了签名。请核对 API Key 与 Secret Key 是否配对。",
  "OKX rejected the signature. Check that the key and secret match."
 ],
 "OKX_ACCOUNT_CLOCK": [
  "OKX 拒绝了请求时间。请同步本机时间再试。",
  "OKX rejected the request timestamp. Synchronize the host clock."
 ],
 "OKX_ACCOUNT_DENIED": [
  "OKX 拒绝了本次认证，但没有返回可确认的细分原因。请核对站点、出网 IP 和密钥。",
  "OKX denied authentication without a recognized subtype. Check the site, IP binding and credentials."
 ],
 "OKX_ACCOUNT_READ_PERMISSION_REQUIRED": [
  "OKX 没有为此 Key 返回 Read 权限，未读取余额。",
  "OKX did not report Read permission, so no balance was retrieved."
 ],
 "OKX_ACCOUNT_RATE_LIMIT": [
  "OKX 限流，稍后再试。",
  "OKX rate limited this request. Try again later."
 ],
 "OKX_ACCOUNT_UPSTREAM_UNAVAILABLE": [
  "当前无法连到所选 OKX 站点，未切换到其他站点。",
  "The configured OKX endpoint is unavailable. No region fallback was attempted."
 ],
 "OKX_ACCOUNT_INVALID_RESPONSE": [
  "OKX 返回的数据无法核验，未展示余额。",
  "The OKX response could not be verified; no balance was shown."
 ]
};
 const explain=(code)=>Object.hasOwn(okxErrors,code)?t(...okxErrors[code]):t('未能读取，核对站点、Read 权限和网络。','Could not read balance. Check region, Read permissions and connectivity.');
 const permissionLabels={read_only:'Read',trade:'Trade',withdraw:'Withdraw'};
 const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let list=[], selected='', editing='', notice='', balance=null, busy=null, provider='okx', ready=false, vaultState='disabled', vaultUnavailable=0;
 const slot=()=>body.querySelector('[data-account-live]');
 const balances=new Map();
 const overview=()=>!!slot()?.hasAttribute('data-portfolio-live');
 const validAccount=a=>a&&typeof a.label==='string'&&typeof a.id==='string'&&/^[a-f0-9]{32}$/.test(a.version);
 const currentReceipt=a=>{const v=balances.get(a?.id);return v?.account_version===a?.version?v:null;};
 function balanceTable(data){
  return data.balances.length?'<div class="conn-scroll"><table><thead><tr><th scope="col">'+t('币种','Currency')+'</th><th scope="col">'+t('权益','Equity')+'</th><th scope="col">'+t('可用','Available')+'</th></tr></thead><tbody>'+data.balances.map(b=>'<tr><th scope="row">'+esc(b.currency)+'</th><td>'+esc(b.equity)+'</td><td>'+esc(b.available)+'</td></tr>').join('')+'</tbody></table></div>':'<p>'+t('OKX 未返回 BTC 或 USDT 记录，不代表账户资产为零。','No BTC or USDT records returned. This does not mean the account is empty.')+'</p>';
 }
 function paintOverview(out,focus){
  let html='<div class="conn-meta"><h2>OKX · '+t('交易账户余额','Trading Account Balances')+'</h2><div class="conn-actions"><button type="button" data-page="connections" data-account-target="okx">'+t('管理账户','Manage accounts')+'</button></div></div>';
  html+='<p class="conn-subtext">'+t('只列 BTC / USDT，按账户和币种分开展示。不包含资金账户或其他币种。','BTC / USDT only, separated by account and currency. Excludes funding accounts and other currencies.')+'</p>';
  if(!ready)html+='<div class="conn-stage"><p>'+t('正在确认本机账户连接。','Checking local account connections.')+'</p>'+(busy?'':'<div class="conn-actions">'+button('reload',t('重新读取账户','Reload accounts'))+'</div>')+'</div>';
  else if(!list.length)html+='<div class="conn-stage"><p>'+t('尚未配置 OKX 账户。','No OKX accounts configured.')+'</p></div>';
  else html+='<div class="conn-portfolio-grid">'+list.map(a=>{
   const v=currentReceipt(a), caption=v?t('上次读取：','Last read: ')+window.BPDisplay.time(v.retrieved_at):t('本标签页尚未读取。','Not read in this tab.');
   return '<article class="conn-stage conn-portfolio-card" data-balance-account="'+esc(a.id)+'"><div class="conn-meta"><div><h3>'+esc(a.label)+'</h3><p>'+esc(caption)+'</p></div><div class="conn-actions"><button type="button" data-portfolio-read="'+esc(a.id)+'"'+(busy?' disabled':'')+'>'+ (v?t('刷新余额','Refresh balance'):t('读取余额','Read balance'))+'</button></div></div>'+(v?balanceTable(v):'')+'</article>';
  }).join('')+'</div>';
  out.innerHTML=html+'<p class="conn-status conn-subtext" role="status">'+esc(notice)+'</p>';
  if(focus)out.querySelector(focus)?.focus({preventScroll:true});
 }
 const active=()=>list.find(a=>a.id===selected);
 const button=(action,label,primary=false)=>'<button type="button" data-conn-action="'+action+'"'+(primary?' class="primary"':'')+(busy?' disabled':'')+'>'+label+'</button>';
 function paint(focus){
  const out=slot();if(!out)return;
  if(overview()){paintOverview(out,focus);return;}
  body.querySelectorAll('[data-conn-provider]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.connProvider===provider)));
  if(provider==='hithink'){
   out.innerHTML=window.BPDisplay.copy('<h2>同花顺</h2><section data-hithink-ledger></section>');return;
  }
  const account=active();
  const rows=list.map(a=>'<button type="button" class="conn-account" data-conn-id="'+esc(a.id)+'" aria-pressed="'+(a.id===selected)+'"'+(busy?' disabled':'')+'><b>'+esc(a.label)+'</b><small>'+esc(regions[a.region]||(a.managed?window.BPDisplay.copy('启动配置'):'—'))+(a.storage==='vault'?t(' · 加密保存',' · Encrypted locally'):a.storage==='session'?t(' · 仅本次服务',' · Session only'):'')+((balance&&balance.account_id===a.id)?' · '+esc(balance.key_permissions.map(p=>permissionLabels[p]).join(' / ')):t(' · 权限待验证',' · Permissions unverified'))+'</small></button>').join('');
  let html=window.BPDisplay.copy('<div class="conn-meta"><h2>OKX 账户</h2><div class="conn-actions">')+(ready?button('add',window.BPDisplay.copy('＋ 添加账户'),true):button('reload',window.BPDisplay.copy('重新读取')))+window.BPDisplay.copy('</div></div>')+'<p class="conn-subtext">'+(vaultState==='ready'?t('可选仅本次服务或加密保存。加密保存的连接可在重启后恢复。','Choose session only or encrypted local storage. Encrypted connections return after restart.'):vaultState==='locked'?t('加密库当前锁定，无法加载或保存加密连接。可继续使用本次服务模式。','The vault is locked. Encrypted connections cannot be loaded or saved. Session mode is available.'):t('默认仅本次服务，重启后需重新录入。部署端可启用加密保存。','Session only by default; re-enter keys after restart. Encrypted storage can be enabled at deployment.'))+(vaultUnavailable?t(' 部分加密连接校验失败，未加载。',' Some encrypted connections did not verify and were not loaded.'):'')+'</p>';
  html+=rows?window.BPDisplay.copy('<div class="conn-accounts" aria-label="已配置账户">')+rows+'</div>':(!editing?'<div class="conn-stage"><h3>'+(busy?window.BPDisplay.copy('正在读取账户列表…'):window.BPDisplay.copy('没有可显示的账户'))+'</h3><p>'+t('添加有 Read 权限的 OKX Key，分别读取账户余额。','Add an OKX key with Read permission to query each account.')+'</p></div>':'');
  if(editing==='add'||editing==='replace'||editing==='rename'){
   const current=editing==='add'?null:account;
   html+='<form class="conn-stage conn-editor" data-conn-editor autocomplete="off"><h3>'+({add:t('添加账户','Add account'),replace:t('替换 API 密钥','Replace API key'),rename:window.BPDisplay.copy('重命名账户')}[editing])+window.BPDisplay.copy('</h3><label>账户名称<input name="label" maxlength="40" required value="')+esc(current?.label||'')+'"></label>';
   if(editing!=='rename')html+=window.BPDisplay.copy('<label>注册站点<select name="region">')+Object.entries(regions).map(([key,value])=>'<option value="'+key+'"'+(key===current?.region?' selected':'')+'>'+value+'</option>').join('')+'</select></label>'+[['api_key','API Key'],['api_secret','Secret Key'],['passphrase','Passphrase']].map(([key,label])=>'<label>'+label+'<input type="password" autocomplete="new-password" name="'+key+'" maxlength="256" required spellcheck="false"></label>').join('')+'<p>'+t('查询余额需要 Read。交易所返回的权限据实显示；此页面不会执行交易、划转或提现。','Balance reads require Read. Permissions come from OKX; this page never trades, transfers, or withdraws.')+'</p>';
   if(editing!=='rename'&&vaultState==='ready')html+='<label>'+t('密钥保管方式','Credential storage')+'<select name="storage"><option value="session">'+t('仅本次服务（重启需重录）','Until restart')+'</option><option value="vault"'+(current?.storage==='vault'?' selected':'')+'>'+t('加密保存到本机','Save encrypted on this device')+'</option></select></label>';
   html+='<div class="conn-actions"><button type="submit" class="primary"'+(busy?' disabled':'')+window.BPDisplay.copy('>保存</button>')+button('cancel',window.BPDisplay.copy('取消'))+'</div></form>';
  }else if(account){
   html+='<div class="conn-stage"><h3>'+esc(account.label)+'</h3><p>'+(editing==='remove'?window.BPDisplay.copy('只移除本机连接，不影响交易所账户或密钥。'):window.BPDisplay.copy('点击后才会查询这个账户的 BTC / USDT 余额。'))+'</p><div class="conn-actions">'+(editing==='remove'?button('confirm',window.BPDisplay.copy('确认移除'),true)+button('cancel',window.BPDisplay.copy('取消')):button('read',t('读取余额','Read balance'),true)+(account.managed?'':button('rename',window.BPDisplay.copy('重命名'))+button('replace',window.BPDisplay.copy('替换密钥'))+button('remove',window.BPDisplay.copy('移除'))) )+'</div></div>';
  }
  if(balance&&!editing)html+='<div class="conn-results"><div class="conn-result-head"><b>'+esc(account?.label)+window.BPDisplay.copy(' · 余额</b><small>读取于 ')+esc(window.BPDisplay.time(balance.retrieved_at))+'</small></div>'+(balance.balances.length?window.BPDisplay.copy('<div class="conn-scroll"><table><thead><tr><th scope="col">币种</th><th scope="col">权益</th><th scope="col">可用</th></tr></thead><tbody>')+balance.balances.map(b=>'<tr><th scope="row">'+esc(b.currency)+'</th><td>'+esc(b.equity)+'</td><td>'+esc(b.available)+'</td></tr>').join('')+'</tbody></table></div>':window.BPDisplay.copy('<p>未返回 BTC 或 USDT 记录，不代表账户资产为零。</p>'))+'</div>';
  html+='<p class="conn-status conn-subtext" role="status" aria-live="polite">'+esc(notice)+'</p>';
  out.innerHTML=html;if(focus)out.querySelector(focus)?.focus({preventScroll:true});
 }
 async function call(path,payload){
  if(busy)return;
  const job=busy=new AbortController(), id=selected;
  const reading=path==='query', target=reading?payload.account_id:id;
  if(reading){balance=null;balances.delete(target);}
  notice=reading?t('正在向 OKX 核验权限并查询余额…','Checking key permissions with OKX and reading balance…'):payload?window.BPDisplay.copy('正在保存…'):'';
  paint();
  try{
   const r=await fetch('/api/v1/live/'+path,{mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:job.signal,...(payload?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}:{})});
   if(!r.ok){const issue=r.headers.get('content-type')?.includes('application/json')?await r.json().catch(()=>null):null;throw Error(Object.hasOwn(okxErrors,issue?.code)?issue.code:String(r.status));}
   const data=await r.json();if(busy!==job||!slot())return;
   if(reading){
    if(data.account_id!==target||data.account_version!==list.find(a=>a.id===target)?.version||data.source!=='OKX_ACCOUNT_READ_ONLY'||data.simulated!==false||!Array.isArray(data.key_permissions)||!data.key_permissions.includes('read_only')||data.key_permissions.length>3||!data.key_permissions.every(p=>Object.hasOwn(permissionLabels,p))||new Set(data.key_permissions).size!==data.key_permissions.length||typeof data.retrieved_at!=='string'||!Array.isArray(data.balances)||data.balances.length>2||!data.balances.every(b=>['BTC','USDT'].includes(b?.currency))||new Set(data.balances.map(b=>b.currency)).size!==data.balances.length)throw Error();
    if(!overview()&&id===target)balance=data;
    balances.set(target,data);notice=window.BPDisplay.copy('已读取当前账户。');
   }else{
    if(!Array.isArray(data.accounts)||!data.accounts.every(validAccount)||typeof data.volatile!=='boolean')throw Error();
    const added=payload?.action==='add'&&data.accounts.find(x=>!list.some(y=>y.id===x.id));
    vaultState=['ready','locked'].includes(data.vault_state)?data.vault_state:'disabled';vaultUnavailable=Number.isInteger(data.vault_unavailable_accounts)&&data.vault_unavailable_accounts>0;
    list=data.accounts; for(const [key,receipt] of balances)if(!list.some(a=>a.id===key&&a.version===receipt.account_version))balances.delete(key);
    selected=added?.id||(active()?selected:list[0]?.id||'');editing='';ready=true;
    if(payload){balance=null;notice=payload.action==='remove'?window.BPDisplay.copy('已移除本机连接。'):window.BPDisplay.copy('已保存。未向交易所验证连接。');}
   }
  }catch(e){if(job===busy&&!payload){ready=false;list=[];balances.clear();}if(job===busy)notice=e.message==='429'?window.BPDisplay.copy('查询太频繁，稍后再试。'):reading?explain(e.message):payload?window.BPDisplay.copy('未确认保存。核对字段，密钥需要重新输入。'):window.BPDisplay.copy('未能读取本机账户列表。');}
  finally{if(busy===job){busy=null;paint(reading?(overview()?'[data-portfolio-read="'+CSS.escape(target)+'"]':'[data-conn-action="read"]'):editing?'[name="label"]':payload?'[data-conn-action="add"]':null);}}
 }
 function drawPortfolio(){
  editing='';notice='';balance=null;ready=false;
  busy?.abort();busy=null;
  body.innerHTML='<section class="connections-page"><header class="pro-title"><h1 id="page-title">'+t('资产总览','Portfolio Overview')+'</h1><p class="sub">'+t('A 股账本与 OKX 余额独立展示，不折算或合计。仅在你点击读取时向对应平台查询。','A-share ledger holdings and OKX balances are shown separately, without conversion or aggregation. A provider is queried only when you choose to read.')+'</p></header>'+
   window.BPPageSections.render('portfolio',t('资产分类','Asset categories'),[
    ['ashare',t('A 股账本','A-share ledger'),'<section class="conn-main" data-portfolio-ledger aria-labelledby="portfolio-ledger-title"><div class="conn-meta"><h2 id="portfolio-ledger-title">'+t('A 股 · 同花顺投资账本','A-shares · HiThink Investment Ledger')+'</h2><div class="conn-actions"><button type="button" data-page="connections" data-account-target="hithink">'+t('管理账本连接','Manage ledger connection')+'</button></div></div><section data-hithink-ledger data-ledger-overview></section></section>'],
    ['okx',t('OKX 余额','OKX balances'),'<section class="conn-main" data-account-live data-portfolio-live></section>'],
   ])+'</section>';
  void call('accounts');
 }
 function draw(){
  body.innerHTML=window.BPDisplay.copy('<section class="connections-page"><header class="pro-title"><h1 id="page-title">账户连接</h1><p class="sub">在此添加、切换和管理账户。</p></header><div class="conn-layout"><aside class="conn-list" aria-label="平台"><h2>平台</h2><button type="button" class="conn-choice" data-conn-provider="okx"><b>OKX</b></button><button type="button" class="conn-choice" data-conn-provider="hithink"><b>同花顺</b></button></aside><section class="conn-main" data-account-live aria-label="账户管理"></section></div></section>');
  paint();if(!ready&&!busy)void call('accounts');
 }
 document.addEventListener('click',e=>{const to=e.target.closest('[data-account-target]')?.dataset.accountTarget;if(['okx','hithink'].includes(to))provider=to;},true);
 body.addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b||!slot()||busy)return;
  if(b.dataset.connProvider){provider=b.dataset.connProvider;editing='';balance=null;notice='';paint();return;}
  if(b.dataset.connId&&list.some(a=>a.id===b.dataset.connId)){selected=b.dataset.connId;editing='';balance=null;notice='';paint('[aria-pressed="true"].conn-account');return;}
  const action=b.dataset.connAction;
  if(overview()&&b.dataset.portfolioRead&&ready&&list.some(a=>a.id===b.dataset.portfolioRead)){void call('query',{action:'okx_balance',account_id:b.dataset.portfolioRead});return;}
  if(action==='read'&&active())void call('query',{action:'okx_balance',account_id:selected});
  else if(action==='confirm'&&active()&&!active().managed&&editing==='remove')void call('accounts',{action:'remove',id:selected});
  else if(action==='reload')void call('accounts');
  else if(action==='cancel'){editing='';paint('[data-conn-action="add"]');}
  else if(action==='add'||(['replace','rename','remove'].includes(action)&&active()&&!active().managed)){editing=action;balance=null;notice='';paint(action==='remove'?'[data-conn-action="cancel"]':'[name="label"]');}
 });
 body.addEventListener('keydown',e=>{if(e.key==='Escape'&&slot()&&editing&&!busy){e.preventDefault();editing='';paint('[data-conn-action="add"]');}});
 body.addEventListener('submit',e=>{
  const f=e.target.closest('[data-conn-editor]');if(!f)return;e.preventDefault();
  if(busy||!['add','replace','rename'].includes(editing))return;
  const values=Object.fromEntries(new FormData(f));
  f.querySelectorAll('[type=password]').forEach(x=>x.value='');
  void call('accounts',{action:editing,...(editing==='add'?{}:{id:selected}),...values});
 });
 new MutationObserver(()=>{if(!slot()&&(ready||busy||editing)){busy?.abort();busy=null;ready=false;editing='';list=[];balance=null;notice='';}}).observe(body,{childList:true,subtree:true});
 return {draw,drawPortfolio};
};
