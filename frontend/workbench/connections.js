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
  "IP 未获此密钥 授权。检查 OKX 的绑定设置和本机实际出网 IP。",
  "The outgoing IP is not allowed by this key."
 ],
 "OKX_ACCOUNT_PASSPHRASE": [
  "OKX 拒绝了 密钥口令。请检查创建接口密钥时设置的口令。",
  "OKX rejected the API passphrase."
 ],
 "OKX_ACCOUNT_KEY": [
  "OKX 不识别此接口密钥，或密钥已失效。请核对站点和密钥状态。",
  "OKX did not recognize this key. Check site and key status."
 ],
 "OKX_ACCOUNT_SIGNATURE": [
  "OKX 拒绝了签名。请核对接口密钥与签名密钥 是否配对。",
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
  "OKX 没有为此密钥 返回只读权限，未读取余额。",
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
 const explain=(code)=>Object.hasOwn(okxErrors,code)?t(...okxErrors[code]):t('未能读取，核对站点、只读权限和网络。','Could not read balance. Check region, Read permissions and connectivity.');
 const permissionLabels={read_only:t('只读','Read'),trade:t('交易','Trade'),withdraw:t('提现','Withdraw')};
 const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let list=[], selected='', editing='', notice='', balance=null, busy=null, provider='okx', ready=false, vaultState='disabled', vaultUnavailable=0;
 const slot=()=>body.querySelector('[data-account-live]');
 const balances=new Map();
 let updates={}, polling=false, generation=0;
 async function snapshots(){
  const current=slot(), rev=generation;
  if(!current||busy||editing||polling||(!overview()&&provider!=='okx'))return;
  polling=true;
  try{
   const r=await fetch('/api/v1/live/snapshots',{headers:{'X-BP-Local':'1'},cache:'no-store',signal:AbortSignal.timeout(5000)});
   if(!r.ok)throw Error();
   const data=await r.json();
   if(current!==slot()||rev!==generation||busy||editing||(!overview()&&provider!=='okx'))return;
   if(!data.accounts.every(validAccount))return;
   const changed=JSON.stringify([list,updates])!==JSON.stringify([data.accounts,data.updates]);
   for(const key of detailState.keys())if(!data.accounts.some(a=>a.version===key))detailState.delete(key);
   list=data.accounts;updates=data.updates;balances.clear();
   for(const a of list){
    const value=updates[a.id]?.snapshot;
    if(value&&value.account_version===a.version)balances.set(a.id,value);
   }
   if(!active())selected=list[0]?.id||'';
   balance=currentReceipt(active());
   if(changed||!ready){
    const field=document.activeElement,key=field?.dataset.filter,id=field?.closest('[data-records]')?.dataset.records;
    const selection=key&&field.type==='search'?[field.selectionStart,field.selectionEnd]:null;
    ready=true;paint();void refreshRecords();
    if(key&&id){
     const input=current.querySelector('[data-records="'+CSS.escape(id)+'"] [data-filter="'+CSS.escape(key)+'"]');
     input?.focus({preventScroll:true});if(input&&selection)input.setSelectionRange(...selection);
    }
   }
  }catch{if(current===slot()&&!editing&&!busy&&overview()){notice=t('本机连接中断，显示的结果可能已过期。','Local connection lost. Results may be stale.');paint();}}
  finally{polling=false;}
 }
 setInterval(()=>{if(!document.hidden){void snapshots();void refreshRecords();}},10000);
 const warning=a=>updates[a?.id]?.stale?t('更新失败或已过期，请检查连接。','Stale or failed. Check connection. '):'';
 const overview=()=>!!slot()?.hasAttribute('data-portfolio-live');
 const validAccount=a=>a&&typeof a.label==='string'&&typeof a.id==='string'&&/^[a-f0-9]{32}$/.test(a.version);
 const currentReceipt=a=>{const v=balances.get(a?.id);return v?.account_version===a?.version?v:null;};
 const tabs={balance:t('余额','Balances'),positions:t('持仓','Positions'),pending:t('当前委托','Open orders'),orders:t('历史订单','Order history'),fills:t('历史成交','Fills')};
 const fields={
  positions:'instId posSide pos upl ccy instType lever avgPx markPx uTime',
  pending:'instId ordId state ordType side posSide px sz tgtCcy accFillSz cTime uTime',
  fills:'instId side fillPnl fee feeCcy fillPx fillSz posSide fillTime ordId tradeId ts'
 };
 fields.orders=fields.pending+' avgPx';
 const headers={
  instType:t('产品','Product'),instId:t('交易对 / 合约','Pair / contract'),posSide:t('持仓方向','Position side'),pos:t('持仓量','Position size'),
  lever:t('杠杆','Leverage'),avgPx:t('均价','Average price'),markPx:t('标记价格','Mark price'),upl:t('未实现盈亏','Unrealized P&L'),
  ccy:t('保证金币种','Margin currency'),uTime:t('更新时间','Updated'),ordId:t('订单号','Order ID'),state:t('状态','Status'),
  ordType:t('委托类型','Order type'),side:t('方向','Side'),px:t('委托价','Order price'),sz:t('委托量','Order size'),
  tgtCcy:t('数量口径','Size unit'),accFillSz:t('累计成交','Filled size'),cTime:t('下单时间','Order time'),tradeId:t('成交号','Trade ID'),
  fillPx:t('成交价','Fill price'),fillSz:t('成交量','Fill size'),fee:t('手续费','Fee'),feeCcy:t('手续费币种','Fee currency'),
  fillPnl:t('单笔平仓盈亏','Closing P&L per fill'),fillTime:t('成交时间','Fill time'),ts:t('记录时间','Recorded')
 };
 const products={SPOT:t('现货','Spot'),MARGIN:t('杠杆交易','Margin'),SWAP:t('永续合约','Perpetual swaps'),FUTURES:t('交割合约','Futures'),OPTION:t('期权','Options')};
 const labels={...products,partially_filled:t('部分成交（仍挂单）','Partially filled (open)'),live:t('未成交挂单','Open'),filled:t('已成交','Filled'),
  canceled:t('已撤销','Canceled'),mmp_canceled:t('做市商保护撤单','Canceled by market maker protection'),buy:t('买入','Buy'),sell:t('卖出','Sell'),
  long:t('多头','Long'),short:t('空头','Short'),net:t('净持仓','Net'),limit:t('限价','Limit'),market:t('市价','Market'),
  post_only:t('只挂单','Post only'),fok:t('全部成交或取消','Fill or kill'),ioc:t('立即成交并取消剩余','Immediate or cancel'),
  optimal_limit_ioc:t('最优限价立即成交','Optimal limit IOC'),mmp:t('做市商保护','Market maker protection'),mmp_and_post_only:t('做市商保护只挂单','MMP post only'),
  base_ccy:t('基础币','Base currency'),quote_ccy:t('计价币','Quote currency')};
 const moneyFields=new Set(['upl','fillPnl','fee']);
 const quantityFields=new Set(['sz','accFillSz','px','avgPx','pos','lever','fillPx','fillSz','markPx']);
 const fmtAsset=(v,places=2,fixed=true)=>window.BPDisplay.assetDecimal(v,places,fixed);
 const moneyCurrencies=new Set(['USD','USDT','USDC','CNY','CNH','EUR','GBP','JPY','HKD','AUD','CAD','CHF','SGD','KRW']);
 const fmtBalance=(v,currency)=>moneyCurrencies.has(currency)?fmtAsset(v):fmtAsset(v,3,false);
 function value(k,v){
  if(v==null||v==='')return '—';
  if(['side','state','posSide','ordType','instType','tgtCcy'].includes(k))return Object.hasOwn(labels,v)?labels[v]:t('未知','Unknown');
  if(moneyFields.has(k))return fmtAsset(v);
  if(quantityFields.has(k))return fmtAsset(v,3,false);
  return ['fillTime','ts','uTime','cTime'].includes(k)?window.BPDisplay.time(v):v;
 }
 const pnlClass=(key,x)=>['upl','fillPnl'].includes(key)&&typeof x==='string'&&/^-?\d+(?:\.\d+)?$/.test(x)?Number(x)>0?' class="bp-pnl-positive"':Number(x)<0?' class="bp-pnl-negative"':'':'';
 const notes={
  ordersArchive:t('近 3 个月已结束订单，不含零成交撤单。','Closed orders from the last 3 months, excluding cancellations without fills.'),
  fillsArchive:t('近 3 个月成交。','Fills from the last 3 months.'),
  positions:t('当前交易账户持仓，净持仓正多负空。','Trading positions. Positive net size is long, negative is short.'),
  pending:t('未完成普通订单，部分成交仍可能挂单。','Open orders include partially filled orders.'),
  orders:t('近 7 天已结束订单，零成交撤单仅保留约 2 小时。','Closed orders from the last 7 days. Unfilled cancellations remain for about 2 hours.'),
  fills:t('近 3 天成交。','Fills from the last 3 days.')
 };
 const detailState=new Map();
 let detailPolling=false;
 function details(a){
  if(!detailState.has(a.version))detailState.set(a.version,{section:'balance',product:'SPOT',filters:{}});
  const state=detailState.get(a.version);
  const {section,product,data}=state,short=section.replace('Archive','');
  let html='<section class="conn-results" data-records="'+esc(a.id)+'"><div class="conn-actions bp-asset-section-tabs" aria-label="'+t('账户记录','Account records')+'">'+Object.entries(tabs).map(([k,v])=>'<button type="button" data-record="'+k+'" aria-pressed="'+(short===k)+'" class="'+(short===k?'primary':'')+'">'+v+'</button>').join('')+'</div>';
  if(section==='balance')return html+(currentReceipt(a)?balanceTable(currentReceipt(a)):'<p class="bp-asset-empty">'+t('尚未取得本账户余额快照。','No balance snapshot retrieved for this account yet.')+'</p>')+'</section>';
  html+='<div class="conn-actions bp-asset-record-tools">';
  if(section!=='positions')html+='<label>'+t('产品类型','Product')+' <select data-product>'+Object.entries(products).map(([k,v])=>'<option value="'+k+'" '+(product===k?'selected':'')+'>'+v+'</option>').join('')+'</select></label>';
  if(['orders','fills'].includes(short))html+='<button type="button" data-record="'+(section===short?short+'Archive':short)+'">'+(section===short?t('较早记录 · 近 3 个月','Archive · 3 months'):t('返回近期记录','Recent records'))+'</button>';
  html+='</div><p class="conn-subtext">'+notes[section]+(short==='fills'?t('费用负为扣费、正为返佣；平仓盈亏为单笔原值，不是账户累计净收益，未提供结算币种不推断。',' Negative fees are charges, positive fees are rebates. Closing P&L is per fill, not total account return; the settlement currency is not inferred.'):'')+(section==='positions'?'':t('每页至多 50 条。',' Up to 50 rows per page.'))+t('衍生品按张，现货成交按基础币。',' Derivatives use contracts, spot fills use base currency.')+'</p>';
  if(state.loading)html+='<p role="status">'+t('等待后台快照…','Waiting for background snapshot…')+'</p>';
  if(state.denied)html+='<p role="status">'+t('读取授权失效，旧快照已隐藏。','Read authorization failed; previous snapshot hidden.')+'</p>';
  if(state.failed||data?.stale)html+='<p role="status">'+t('本项更新失败，记录可能过期。请检查读取权限。','Update failed. Records may be stale. Check read permissions.')+'</p>';
  if(state.stale&&!state.failed)html+='<p role="status">'+t('当前显示上次快照，等待后台更新。','Showing the previous snapshot while updating.')+'</p>';
  if(data){
   html+='<div class="bp-asset-record-meta"><small>'+t('读取于 ','Retrieved ')+esc(window.BPDisplay.time(data.retrieved_at))+'</small><small>'+data.rows.length+t(' 条已加载',' rows loaded')+'</small></div>';
   const columns=fields[short].split(' ').filter(k=>data.rows.some(r=>r[k]!=null));
   html+=data.rows.length?'<div class="conn-scroll" tabindex="0" role="region" aria-label="'+t('账户明细，可横向滚动','Account records, scroll horizontally')+'"><table><thead><tr>'+columns.map(k=>'<th scope="col" data-column="'+k+'">'+headers[k]+'</th>').join('')+'</tr></thead><tbody>'+data.rows.map(r=>'<tr>'+columns.map(k=>'<td'+pnlClass(k,r[k])+'>'+esc(value(k,r[k]))+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>':'<p>'+t('本页没有记录。','No records on this page.')+'</p>';
  }
  return html+'<div class="conn-actions bp-asset-record-nav">'+(state.after?'<button type="button" data-record="'+section+'">'+t('回到首页','First page')+'</button>':'')+(data?.after?'<button type="button" data-older>'+t('更早记录','Older records')+'</button>':'')+'</div></section>';
 }
 function filters(out){
  for(const node of out.querySelectorAll('[data-records]')){
   const a=list.find(x=>x.id===node.dataset.records),state=detailState.get(a?.version);
   const table=node.querySelector('table');
   if(!table||!state)continue;
   if(state.section==='balance'){
    if(overview()||table.rows.length>3)window.BPDisplay.filterTable(table,[[0,t('币种','Currency'),'search','currency']],state.filters,overview()?{pageSize:8}:{});
    continue;
   }
   const columns=Array.from(table.querySelectorAll('th'),h=>h.dataset.column);
   window.BPDisplay.filterTable(table,['instId','instType','side','posSide','state','ccy'].map(k=>[columns.indexOf(k),headers[k],k==='instId'?'search':'select',k]),state.filters,overview()?{pageSize:8}:{});
  }
 }
 function visibleRecord(){
  const current=slot(), a=active(), node=current?.querySelector('[data-records]');
  if(document.hidden||!current||!a||!node||node.dataset.records!==a.id||!node.getClientRects().length||editing||busy)return null;
  const state=detailState.get(a.version);
  return state&&state.section!=='balance'?{current,a,state}:null;
 }
 function repaintRecords(current){
  const field=document.activeElement,key=field?.dataset.filter,id=field?.closest('[data-records]')?.dataset.records;
  const selection=key&&field.type==='search'?[field.selectionStart,field.selectionEnd]:null;
  paint();
  if(key&&id){
   const input=current.querySelector('[data-records="'+CSS.escape(id)+'"] [data-filter="'+CSS.escape(key)+'"]');
   input?.focus({preventScroll:true});if(input&&selection)input.setSelectionRange(...selection);
  }
 }
 async function refreshRecords(){
  const context=visibleRecord();if(!context||detailPolling)return;
  const {current,a,state}=context, rev=generation;
  const valid=()=>{const next=visibleRecord();return next?.current===current&&next.a.version===a.version&&next.state===state&&rev===generation;};
  detailPolling=true;
  try{
   const product=state.section==='positions'?'SPOT':state.product;
   const response=await fetch('/api/v1/live/detail-cache',{method:'POST',headers:{'Content-Type':'application/json','X-BP-Local':'1'},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(5000),body:JSON.stringify({id:a.id,version:a.version,section:state.section,product,after:state.after||''})});
   if(!response.ok){
    const problem=await response.json().catch(()=>null);
    if(valid()){
     // Only rejection of this identity/range invalidates the last known data.
     const denied=response.status===401||response.status===403||problem?.code==='DETAIL_AUTH_REQUIRED';
     const invalid=response.status===422&&problem?.code==='DETAIL_SCOPE_INVALID';
     if(denied||invalid)state.data=null;
     state.denied=denied;state.failed=!denied;state.stale=!!state.data;state.loading=false;
     repaintRecords(current);
    }
    return;
   }
   const packet=await response.json();if(!valid())return;
   if(packet.account_id!==a.id||packet.account_version!==a.version||packet.section!==state.section||packet.product!==product||packet.cursor!==(state.after||'')||!['waiting','snapshot','stale','failed','denied'].includes(packet.state)||packet.snapshot!==null&&!Array.isArray(packet.snapshot?.rows))throw Error();
   const old=JSON.stringify([state.data,state.loading,state.failed,state.stale,state.denied]);
   state.data=packet.snapshot;state.loading=packet.state==='waiting';state.failed=packet.state==='failed';state.stale=packet.state==='stale';state.denied=packet.state==='denied';
   if(old!==JSON.stringify([state.data,state.loading,state.failed,state.stale,state.denied]))repaintRecords(current);
  }catch{if(valid()){state.failed=true;state.loading=false;state.stale=!!state.data;repaintRecords(current);}}
  finally{detailPolling=false;const next=visibleRecord();if(next&&next.state!==state)void refreshRecords();}
 }
 function resumeRecords(){
  const context=visibleRecord();if(!context)return;
  const {state,current}=context;
  state.data=null;state.loading=true;state.failed=false;state.denied=false;state.stale=false;
  repaintRecords(current);void refreshRecords();
 }
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)resumeRecords();});
 function showRecords(node,section,product,after=''){
  const a=list.find(x=>x.id===node.dataset.records);if(!a)return;
  const old=detailState.get(a.version);
  const state={section,product,after,filters:old?.section===section&&old.product===product?old.filters:{},loading:section!=='balance'};
  detailState.set(a.version,state);paint();void refreshRecords();
 }
 body.addEventListener('change',e=>{
  const node=e.target.closest('[data-records]');
  if(node&&e.target.matches('[data-product]'))void showRecords(node,detailState.get(list.find(a=>a.id===node.dataset.records).version).section,e.target.value);
 });
 function balanceTable(data){
  return data.balances.length?'<div class="conn-scroll" tabindex="0" role="region" aria-label="'+t('交易账户余额','Trading account balances')+'"><table><thead><tr><th scope="col">'+t('币种','Currency')+'</th><th scope="col">'+t('权益','Equity')+'</th><th scope="col">'+t('可用','Available')+'</th></tr></thead><tbody>'+data.balances.map(b=>'<tr><th scope="row">'+esc(b.currency)+'</th><td>'+esc(fmtBalance(b.equity,b.currency))+'</td><td>'+esc(fmtBalance(b.available,b.currency))+'</td></tr>').join('')+'</tbody></table></div>':'<p>'+t('OKX 未返回交易账户余额记录，不代表账户资产为零。','No trading balances returned. This does not mean the account is empty.')+'</p>';
 }
 function paintOverview(out,focus){
  let html='<div class="conn-meta"><h2>OKX · '+t('交易账户余额','Trading Account Balances')+'</h2><div class="conn-actions"><button type="button" data-page="connections" data-account-target="okx">'+t('管理账户','Manage accounts')+'</button></div></div>';
  html+='<p class="conn-subtext">'+t('交易账户按实际币种展示，不含资金账户，不代表总资产。','Trading account currencies only. Excludes funding accounts.')+'</p>';
  if(!ready)html+='<div class="conn-stage"><p>'+t('正在确认本机账户连接。','Checking local account connections.')+'</p>'+(busy?'':'<div class="conn-actions">'+button('reload',t('重新读取账户','Reload accounts'))+'</div>')+'</div>';
  else if(!list.length)html+='<div class="conn-stage"><p>'+t('尚未配置 OKX 账户。','No OKX accounts configured.')+'</p></div>';
  else {
   const a=active()||list[0],v=currentReceipt(a),state=warning(a),label=x=>x.managed?t('启动配置账户','Deployment account'):x.label;
   const accountTiles=list.map(x=>{
    const snap=currentReceipt(x),failed=warning(x);
    const caption=failed?t('快照可能过期','Snapshot may be stale'):snap?t('已取得快照','Snapshot available'):t('暂无快照','No snapshot');
    return '<button type="button" class="conn-account bp-asset-account" data-conn-id="'+esc(x.id)+'" aria-pressed="'+(x.id===a.id)+'"'+(busy?' disabled':'')+'><b>'+esc(label(x))+'</b><small>'+esc(caption)+'</small></button>';
   }).join('');
   const caption=state||(v?t('本机快照','Local snapshot'):a.storage==='vault'?t('等待自动更新','Awaiting refresh'):t('仅本次服务','Session only'));
   const readTime=v?window.BPDisplay.time(v.retrieved_at):'—';
   const metrics=[
    [t('返回币种数','Currencies returned'),v?String(v.balances.length):'—'],
    [t('快照状态','Snapshot status'),caption],
    [t('读取时间','Retrieved'),readTime]
   ];
   html+='<div class="bp-asset-workspace"><aside class="bp-asset-account-list" aria-label="'+t('已配置账户','Configured accounts')+'"><div class="bp-asset-panel-heading"><b>'+t('账户','Accounts')+'</b><small>'+list.length+'</small></div>'+accountTiles+'</aside>'+
    '<article class="conn-stage conn-portfolio-card bp-asset-panel" data-balance-account="'+esc(a.id)+'"><div class="conn-meta bp-asset-panel-heading"><div><h3>'+esc(label(a))+'</h3><p>'+esc(regions[a.region]||'—')+' · '+(a.storage==='vault'?t('每 5 分钟更新','Refresh every 5 minutes'):t('仅本次服务，重启需重新连接','Session only. Reconnect after restart.'))+'</p></div><div class="conn-actions"><button type="button" data-portfolio-read="'+esc(a.id)+'"'+(busy?' disabled':'')+'>'+ (v?t('刷新余额','Refresh balance'):t('读取余额','Read balance'))+'</button></div></div>'+
    '<dl class="bp-asset-summary">'+metrics.map(([k,z])=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(z)+'</dd></div>').join('')+'</dl>'+details(a)+'</article></div>';
  }
  out.innerHTML=html+'<p class="conn-status conn-subtext" role="status">'+esc(notice)+'</p>';
  filters(out);if(focus)out.querySelector(focus)?.focus({preventScroll:true});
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
  balance=currentReceipt(account);
  const rows=list.map(a=>'<button type="button" class="conn-account" data-conn-id="'+esc(a.id)+'" aria-pressed="'+(a.id===selected)+'"'+(busy?' disabled':'')+'><b>'+esc(a.managed?t('启动配置账户','Deployment account'):a.label)+'</b><small>'+esc(regions[a.region]||(a.managed?window.BPDisplay.copy('启动配置'):'—'))+(a.storage==='vault'?t(' · 加密保存',' · Encrypted locally'):a.storage==='session'?t(' · 仅本次服务',' · Session only'):'')+((balance&&balance.account_id===a.id)?' · '+esc(balance.key_permissions.map(p=>permissionLabels[p]).join(' / ')):t(' · 权限待验证',' · Permissions unverified'))+'</small></button>').join('');
  let html=window.BPDisplay.copy('<div class="conn-meta"><h2>OKX 账户</h2><div class="conn-actions">')+(ready?button('add',window.BPDisplay.copy('＋ 添加账户'),true):button('reload',window.BPDisplay.copy('重新读取')))+window.BPDisplay.copy('</div></div>')+'<p class="conn-subtext">'+(vaultState==='ready'?t('新增连接默认加密保存。切换为临时会删除原密钥。加密保存的连接可在重启后恢复。','New accounts default to encrypted storage. Switching to session removes the stored key. Encrypted connections return after restart.'):vaultState==='locked'?t('加密库当前锁定，无法加载或保存加密连接。可继续使用本次服务模式。','The vault is locked. Encrypted connections cannot be loaded or saved. Session mode is available.'):t('默认仅本次服务，重启后需重新录入。部署端可启用加密保存。','Session only by default; re-enter keys after restart. Encrypted storage can be enabled at deployment.'))+(vaultUnavailable?t(' 部分加密连接校验失败，未加载。',' Some encrypted connections did not verify and were not loaded.'):'')+'</p>';
  html+=rows?window.BPDisplay.copy('<div class="conn-accounts" aria-label="已配置账户">')+rows+'</div>':(!editing?'<div class="conn-stage"><h3>'+(busy?window.BPDisplay.copy('正在读取账户列表…'):window.BPDisplay.copy('没有可显示的账户'))+'</h3><p>'+t('添加有只读权限的 OKX 密钥，分别读取账户余额。','Add an OKX key with Read permission to query each account.')+'</p></div>':'');
  if(editing==='add'||editing==='replace'||editing==='rename'){
   const current=editing==='add'?null:account;
   html+='<form class="conn-stage conn-editor" data-conn-editor autocomplete="off"><h3>'+({add:t('添加账户','Add account'),replace:t('替换接口密钥','Replace API key'),rename:window.BPDisplay.copy('重命名账户')}[editing])+window.BPDisplay.copy('</h3><label>账户名称<input name="label" maxlength="40" required value="')+esc(current?.label||'')+'"></label>';
   if(editing!=='rename')html+=window.BPDisplay.copy('<label>注册站点<select name="region">')+Object.entries(regions).map(([key,value])=>'<option value="'+key+'"'+(key===current?.region?' selected':'')+'>'+value+'</option>').join('')+'</select></label>'+[['api_key',t('接口密钥','API key')],['api_secret',t('签名密钥','Secret key')],['passphrase',t('密钥口令','Passphrase')]].map(([key,label])=>'<label>'+label+'<input type="password" autocomplete="new-password" name="'+key+'" maxlength="256" required spellcheck="false"></label>').join('')+'<p>'+t('查询余额需要只读权限。交易所返回的权限据实显示；此页面不会执行交易、划转或提现。','Balance reads require Read. Permissions come from OKX; this page never trades, transfers, or withdraws.')+'</p>';
   if(editing!=='rename'&&vaultState!=='ready')html+='<label><input required type="checkbox">'+t('无法加密保存，我选择仅本次服务使用，重启需重录','Storage unavailable. Use only until restart.')+'</label><input type="hidden" name="storage" value="session">';
   if(editing!=='rename'&&vaultState==='ready')html+='<label>'+t('密钥保管方式','Credential storage')+'<select name="storage"><option value="session">'+t('仅本次服务（重启需重录）','Until restart')+'</option><option value="vault"'+(editing==='add'||current?.storage==='vault'?' selected':'')+'>'+t('加密保存到本机','Save encrypted on this device')+'</option></select></label>';
   html+='<div class="conn-actions"><button type="submit" class="primary"'+(busy?' disabled':'')+window.BPDisplay.copy('>保存</button>')+button('cancel',window.BPDisplay.copy('取消'))+'</div></form>';
  }else if(account){
   html+='<div class="conn-stage"><h3>'+esc(account.managed?t('启动配置账户','Deployment account'):account.label)+'</h3><p>'+(editing==='remove'?window.BPDisplay.copy('只移除本机连接，不影响交易所账户或密钥。'):warning(account)+(account.storage==='vault'?t('每 5 分钟只读更新交易余额。','Trading balances refresh every 5 minutes.'):t('手动读取交易余额。','Read balances manually.')))+'</p><div class="conn-actions">'+(editing==='remove'?button('confirm',window.BPDisplay.copy('确认移除'),true)+button('cancel',window.BPDisplay.copy('取消')):button('read',t('读取余额','Read balance'),true)+(account.managed?'':button('rename',window.BPDisplay.copy('重命名'))+button('replace',window.BPDisplay.copy('替换密钥'))+button('remove',window.BPDisplay.copy('移除'))) )+'</div></div>';
  }
  if(account&&!editing)html+=details(account);
  html+='<p class="conn-status conn-subtext" role="status" aria-live="polite">'+esc(notice)+'</p>';
  out.innerHTML=html;filters(out);if(focus)out.querySelector(focus)?.focus({preventScroll:true});
 }
 async function call(path,payload){
  if(busy)return;
  const job=busy=new AbortController(), id=selected;
  const reading=path==='query', target=reading?payload.account_id:id;
  generation++;
  notice=reading?t('正在向 OKX 核验权限并查询余额…','Checking key permissions with OKX and reading balance…'):payload?window.BPDisplay.copy('正在保存…'):'';
  paint();
  try{
   const r=await fetch('/api/v1/live/'+path,{mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:job.signal,...(payload?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}:{})});
   if(!r.ok){const issue=r.headers.get('content-type')?.includes('application/json')?await r.json().catch(()=>null):null;throw Error(Object.hasOwn(okxErrors,issue?.code)?issue.code:String(r.status));}
   const data=await r.json();if(busy!==job||!slot())return;
   if(reading){
    if(data.account_id!==target||data.account_version!==list.find(a=>a.id===target)?.version||data.source!=='OKX_ACCOUNT_READ_ONLY'||data.simulated!==false||!Array.isArray(data.key_permissions)||!data.key_permissions.includes('read_only')||data.key_permissions.length>3||!data.key_permissions.every(p=>Object.hasOwn(permissionLabels,p))||new Set(data.key_permissions).size!==data.key_permissions.length||typeof data.retrieved_at!=='string'||!Array.isArray(data.balances)||data.balances.length>2000||!data.balances.every(b=>typeof b?.currency==='string')||new Set(data.balances.map(b=>b.currency)).size!==data.balances.length)throw Error();
    if(!overview()&&id===target)balance=data;
    balances.set(target,data);notice=window.BPDisplay.copy('已读取当前账户。');
   }else{
    if(!Array.isArray(data.accounts)||!data.accounts.every(validAccount)||typeof data.volatile!=='boolean')throw Error();
    const added=payload?.action==='add'&&data.accounts.find(x=>!list.some(y=>y.id===x.id));
    vaultState=['ready','locked'].includes(data.vault_state)?data.vault_state:'disabled';vaultUnavailable=Number.isInteger(data.vault_unavailable_accounts)&&data.vault_unavailable_accounts>0;
    list=data.accounts; for(const [key,receipt] of balances)if(!list.some(a=>a.id===key&&a.version===receipt.account_version))balances.delete(key);
    selected=added?.id||(active()?selected:list[0]?.id||'');editing='';ready=true;
    if(payload){balance=null;notice=payload.action==='remove'?window.BPDisplay.copy('已移除本机连接。'):active()?.storage==='vault'?t('已加密保存。连接将自动只读更新。','Saved encrypted. Read-only refresh enabled.'):t('仅本次服务，重启需重录。','Session only. Re-enter after restart.');}
   }
  }catch(e){if(job===busy&&!payload){ready=false;list=[];balances.clear();}if(job===busy)notice=e.message==='429'?window.BPDisplay.copy('查询太频繁，稍后再试。'):reading?explain(e.message):payload?window.BPDisplay.copy('未确认保存。核对字段，密钥需要重新输入。'):window.BPDisplay.copy('未能读取本机账户列表。');}
  finally{if(busy===job){busy=null;void snapshots();paint(reading?(overview()?'[data-portfolio-read="'+CSS.escape(target)+'"]':'[data-conn-action="read"]'):editing?'[name="label"]':payload?'[data-conn-action="add"]':null);}}
 }
 function drawPortfolio(){
  editing='';notice='';balance=null;ready=false;
  detailState.clear();
  busy?.abort();busy=null;
  body.innerHTML='<section class="connections-page bp-asset-terminal"><header class="bp-asset-header"><h1 id="page-title">'+t('资产总览','Portfolio Overview')+'</h1><p class="sub">'+t('A 股账本与 OKX 交易账户独立展示，不折算或合计。只读 · 本机快照。金额保留 2 位、数量/价格最多 3 位；极小非零显示小于相应单位（负数保留负号）。','A-share ledger and OKX trading accounts are separate, without conversion or aggregation. Read-only · local snapshots. Amounts: 2 decimals; sizes/prices: up to 3. Tiny nonzero values show a signed magnitude bound.')+'</p></header>'+
   window.BPPageSections.render('portfolio',t('资产分类','Asset categories'),[
    ['ashare',t('A 股账本','A-share ledger'),'<section class="conn-main" data-portfolio-ledger aria-labelledby="portfolio-ledger-title"><div class="conn-meta"><h2 id="portfolio-ledger-title">'+t('A 股 · 同花顺投资账本','A-shares · HiThink Investment Ledger')+'</h2><div class="conn-actions"><button type="button" data-page="connections" data-account-target="hithink">'+t('管理账本连接','Manage ledger connection')+'</button></div></div><section data-hithink-ledger data-ledger-overview></section></section>'],
    ['okx',t('OKX 交易账户','OKX trading account'),'<section class="conn-main" data-account-live data-portfolio-live></section>'],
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
  if(b.id==='portfolio-tab-okx'){setTimeout(resumeRecords,0);return;}
  if(b.dataset.connProvider){provider=b.dataset.connProvider;editing='';balance=null;notice='';paint();void refreshRecords();return;}
  if(b.dataset.connId&&list.some(a=>a.id===b.dataset.connId)){selected=b.dataset.connId;const state=detailState.get(active()?.version);if(state&&state.section!=='balance'){state.data=null;state.loading=true;state.failed=false;state.denied=false;}editing='';balance=null;notice='';paint('[aria-pressed="true"].conn-account');void refreshRecords();return;}
  const node=b.closest('[data-records]');
  if(node&&(b.hasAttribute('data-record')||b.hasAttribute('data-older'))){
   const a=list.find(x=>x.id===node.dataset.records),old=detailState.get(a?.version);
   void showRecords(node,b.dataset.record||old?.section,old?.product||'SPOT',b.hasAttribute('data-older')?old?.data?.after:'');return;
  }
  const action=b.dataset.connAction;
  if(overview()&&b.dataset.portfolioRead&&ready&&list.some(a=>a.id===b.dataset.portfolioRead)){void call('query',{action:'okx_balance',account_id:b.dataset.portfolioRead});return;}
  if(action==='read'&&active())void call('query',{action:'okx_balance',account_id:selected});
  else if(action==='confirm'&&active()&&!active().managed&&editing==='remove')void call('accounts',{action:'remove',id:selected});
  else if(action==='reload')void call('accounts');
  else if(action==='cancel'){editing='';paint('[data-conn-action="add"]');}
  else if(action==='add'||(['replace','rename','remove'].includes(action)&&active()&&!active().managed)){editing=action;balance=null;notice='';paint(action==='remove'?'[data-conn-action="cancel"]':'[name="label"]');}
 });
 body.addEventListener('keydown',e=>{if(e.key==='Escape'&&slot()&&editing&&!busy){e.preventDefault();editing='';paint('[data-conn-action="add"]');}});
 body.addEventListener('invalid',e=>{
  if(e.target.closest('[data-conn-editor]')&&e.target.validity.valueMissing)e.target.setCustomValidity(t('请填写此项。','Please fill in this field.'));
 },true);
 body.addEventListener('input',e=>{if(e.target.matches('[data-conn-editor] input'))e.target.setCustomValidity('');});
 body.addEventListener('submit',e=>{
  const f=e.target.closest('[data-conn-editor]');if(!f)return;e.preventDefault();
  if(busy||!['add','replace','rename'].includes(editing))return;
  const values=Object.fromEntries(new FormData(f));
  f.querySelectorAll('[type=password]').forEach(x=>x.value='');
  void call('accounts',{action:editing,...(editing==='add'?{}:{id:selected}),...values});
 });
 new MutationObserver(()=>{if(!slot()&&(ready||busy||editing)){busy?.abort();busy=null;ready=false;editing='';list=[];balance=null;notice='';detailState.clear();}}).observe(body,{childList:true,subtree:true});
 return {draw,drawPortfolio};
};
