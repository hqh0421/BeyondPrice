(() => {
 'use strict';
 const root=document.getElementById('body');
 if(!root)return;
 const t=(zh,en)=>document.documentElement.lang==='en-US'?en:zh;
 const kinds={broker_synced:t('券商同步账本','Broker-synced ledger'),margin_synced:t('融资融券同步账本','Margin ledger'),manual:t('手工账本','Manual ledger')};
 const el=(tag,content,cls)=>{const node=document.createElement(tag);if(content!==undefined)node.textContent=content;if(cls)node.className=cls;return node;};
 const known=x=>typeof x==='string'?x:'—';
 const SYNC=/[T ]\d{2}:\d{2}:\d{2}/;
 const time=x=>typeof x==='string'?(window.BPDisplay?.time(x)??x):'—';
 const sync=x=>typeof x==='string'?time(x)+(SYNC.test(x)&&!/([+-]\d{2}:\d{2}|Z)$/i.test(x)?t('（北京时间）',' (Beijing time)'):''):'—';
 function mount(node){
  node.dataset.hithinkMounted='true';
  const card=el('div',undefined,'conn-stage'), actions=el('div',undefined,'conn-actions'), report=el('div',undefined,'conn-results');
  const portfolio=node.hasAttribute('data-ledger-overview');
  const heading=el('h3',portfolio?t('已同步的股票账本','Synced stock ledger'):t('同花顺投资账本','HiThink Investment Ledger'));
  const info=el('p',t('只读取同花顺已经同步的账本账户与持仓，含手工记录；不是券商实时余额，不修改账本，不下单。','Read synced ledger accounts and holdings, including manual records. Not a live broker balance; no writes or orders.'));
  const message=el('p',undefined,'conn-status');message.setAttribute('role','status');
  const selector=el('select');selector.setAttribute('aria-label',t('选择投资账本','Choose a ledger account'));
  const wrap=el('label');wrap.hidden=true;wrap.append(selector);
  const forget=el('button',t('停止更新并清除快照','Stop and clear snapshot'));
  forget.type='button';forget.hidden=true;
  const resume=el('button',t('恢复自动更新','Resume updates'));resume.type='button';resume.hidden=true;
  actions.append(wrap);
  const disconnect=el('button',t('断开本机授权','Disconnect locally'));
  disconnect.type='button';disconnect.hidden=true;
  if(!portfolio)actions.append(forget,resume,disconnect);
  const freshness=el('p',undefined,'conn-status');
  const tabs=el('div',undefined,'conn-actions'),extra=el('div',undefined,'conn-results');
  const sections={positions:t('当前持仓','Positions'),profit:t('区间收益','Period returns'),calendar:t('每日盈亏','Daily P&L'),closed:t('清仓记录','Closed positions'),history:t('资金交易流水','Transactions')};
  let binding=null,section='positions',stamp='',revision=0,opened=false;
  for(const [key,label] of Object.entries(sections)){
   const b=el('button',label);b.type='button';b.dataset.section=key;
   b.onclick=()=>void show(key,1);tabs.append(b);
  }
  function highlight(){
   for(const b of tabs.children){b.classList.toggle('primary',b.dataset.section===section);b.setAttribute('aria-pressed',String(b.dataset.section===section));}
   report.hidden=section!=='positions';extra.hidden=!report.hidden;
  }
  const fieldNames={
   stockName:t('证券名称','Security'),stockCode:t('证券代码','Symbol'),securityName:t('证券名称','Security'),securityCode:t('证券代码','Symbol'),
   profit:t('盈亏','P&L'),totalProfit:t('总盈亏','Total P&L'),profitRate:t('收益率','Return'),date:t('日期','Date'),amount:t('金额','Amount'),
   price:t('价格','Price'),quantity:t('数量','Quantity'),fee:t('费用','Fee'),closeDate:t('清仓日期','Closed'),openDate:t('建仓日期','Opened'),
   dailyProfit:t('当日盈亏','Daily P&L'),netValue:t('净值','Net value'),totalAsset:t('资产','Assets'),totalLiability:t('负债','Liabilities'),
   tradeDate:t('交易日期','Trade date'),tradeType:t('交易类型','Trade type'),tradeAmount:t('交易金额','Trade value'),tradePrice:t('成交价','Trade price'),
   tradeTime:t('交易时间','Trade time'),tradeQuantity:t('交易数量','Trade size'),side:t('买卖方向','Side'),direction:t('方向','Direction'),
   commission:t('佣金','Commission'),stampDuty:t('印花税','Stamp duty'),marketValue:t('市值','Market value'),costPrice:t('成本价','Cost'),
   holdQuantity:t('持仓量','Quantity held'),currentPrice:t('账本报价','Ledger price'),type:t('类型','Type'),page:t('页码','Page'),
   status:t('状态','Status'),accountMode:t('账户模式','Account mode'),balance:t('余额','Balance'),currency:t('币种','Currency'),count:t('数量','Count'),
   total:t('合计','Total'),buyAmount:t('买入金额','Purchases'),sellAmount:t('卖出金额','Sales'),income:t('收益','Income'),dayProfit:t('当日盈亏','Daily P&L'),
   time:t('时间','Time'),profitLoss:t('盈亏','P&L'),returnRate:t('收益率','Return'),totalCount:t('记录数','Records')
  };
  const types={buy:t('买入','Buy'),sell:t('卖出','Sell'),买入:t('买入','Buy'),卖出:t('卖出','Sell'),证券买入:t('证券买入','Buy'),证券卖出:t('证券卖出','Sell'),
   dividend:t('分红','Dividend'),transfer:t('转账','Transfer'),cash:t('现金','Cash'),margin:t('融资融券','Margin'),closed:t('已清仓','Closed'),open:t('持有中','Open')};
  const fieldKey=x=>String(x).replace(/_([a-z])/g,(_,c)=>c.toUpperCase());
  const filters={};
  function records(data,key){
   const groups=new Map(), unknown=t('未知','Unknown');
   for(const [path,raw] of data.entries){
    const leaf=fieldKey(path.at(-1)),dated=/^\d{4}-?\d{2}-?\d{2}$/.test(leaf);
    if(path.some(k=>/error|message|token|secret|password|passphrase|api.?key|credential|authorization|密钥|口令/i.test(k)))continue;
    const field=dated?'dailyProfit':leaf;
    const knownField=Object.hasOwn(fieldNames,field);
    if(!knownField&&typeof raw!=='number'&&!/^-?\d+(\.\d+)?%?$/.test(String(raw)))continue;
    const group=JSON.stringify(path.slice(0,dated?undefined:-1));
    if(!groups.has(group))groups.set(group,new Map());
    const row=groups.get(group);
    if(dated)row.set('date',leaf);
    let value=raw==null||raw===''?'—':String(raw);
    if(['side','direction','tradeType','type','status','accountMode'].includes(field)&&value!=='—'){
     const k=value.toLowerCase();value=Object.hasOwn(types,k)?types[k]:unknown;
    }
    if(['time','tradeTime'].includes(field)&&/T.*(Z|[+-]\d\d:\d\d)$/.test(value))value=window.BPDisplay.time(value);
    row.set(field,value);
   }
   if(!groups.size){extra.append(el('p',data.entries.length?t('未识别到可展示的字段。','No supported fields returned.'):t('该区间未返回记录。','No records for this period.')));return;}
   const rows=Array.from(groups.values()),columns=[...new Set(rows.flatMap(r=>Array.from(r.keys())))];
   const heading=k=>Object.hasOwn(fieldNames,k)?fieldNames[k]:unknown+' '+(columns.indexOf(k)+1);
   const scroller=el('div',undefined,'conn-scroll'),table=el('table'),header=table.createTHead().insertRow(),body=table.createTBody();
   for(const col of columns)header.append(el('th',heading(col)));
   for(const item of rows){
    const row=body.insertRow();
    for(const col of columns)row.append(el('td',item.get(col)??'—'));
   }
   scroller.append(table);extra.append(scroller);
   const searchable=['stockName','securityName','stockCode','securityCode','tradeDate','date','tradeTime','closeDate','openDate'];
   const selectable=['side','direction','tradeType'];
   const specs=columns.flatMap((k,i)=>searchable.includes(k)||selectable.includes(k)?[[i,heading(k),selectable.includes(k)?'select':'search',k]]:[]);
   window.BPDisplay.filterTable(table,specs,filters[key]??={});
  }
  async function show(key,page){
   if(pending||!binding)return;
   section=key;highlight();extra.replaceChildren();
   if(key==='positions')return;
   pending=true;controls();extra.append(el('p',t('正在读取…','Loading…')));
   try{
    const d=await ask('read',{action:'report',binding,section:key,page});
    if(!node.isConnected)return;
    extra.replaceChildren(el('p',d.start+t(' 至 ',' to ')+d.end+' · '+(key==='history'?t('每页 20 条 · 第 ','20 per page · Page ')+page+t(' 页',''):t('账本口径','Ledger basis'))));
    records(d,key);
    const nav=el('div',undefined,'conn-actions');
    for(const [n,label] of [[page-1,key==='history'?t('上一页','Previous'):t('较新区间','Newer period')],[page+1,key==='history'?t('下一页','Next'):t('较早区间','Earlier period')]]){
     if(n<1||n>120||(key==='history'&&!d.entries.length&&n>page))continue;
     const b=el('button',label);b.type='button';b.onclick=()=>void show(key,n);nav.append(b);
    }
    extra.append(nav);
   }catch(e){extra.replaceChildren(el('p',errors[e.message]||t('此项暂不可用，请稍后重试。','This section is unavailable. Try again later.')));}
   finally{pending=false;controls();}
  }
  function apply(d){
   forget.hidden=!d.snapshot;resume.hidden=!d.paused;
   const choices=d.choices||[];
   if(binding!==d.binding){
    for(const k of Object.keys(filters))delete filters[k];
    section='positions';extra.replaceChildren();stamp='';binding=d.binding;
   }
   const selected=choices.find(a=>a.selected);
   if(document.activeElement!==selector||pending){
    selector.replaceChildren(...choices.map((a,i)=>new Option((a.name||t('账本 ','Ledger ')+(i+1))+' · '+kinds[a.kind],a.id,false,a.selected)));
    if(!selected)selector.selectedIndex=-1;
   }
   wrap.hidden=(choices.length<2&&!!selected)||!choices.length;
   freshness.textContent=d.paused?t('已停止更新。可在管理账本连接中恢复。','Paused. Resume in ledger settings.'):d.stale?t('更新失败，保留上次结果。请检查连接。','Refresh failed. Showing saved results. Check the connection.'):d.snapshot?t('每 15 分钟更新 · 仅显示当前账本','Updates every 15 minutes · Selected ledger only'):'';
   tabs.hidden=!d.snapshot;
   if(!d.snapshot){report.replaceChildren();stamp='';}
   else if(stamp!==d.snapshot.retrieved_at||!report.childElementCount){
    stamp=d.snapshot.retrieved_at;
    render(d.snapshot,{name:d.snapshot.ledger_name||selected?.name||kinds[selected?.kind]||heading.textContent});
   }
   highlight();
  }
  async function cached(){
   if(!node.isConnected)return;
   const rev=revision;
   try{const d=await ask('snapshot');if(node.isConnected&&rev===revision&&!pending)apply(d);}
   catch{freshness.textContent=t('暂时无法读取本机快照。','Local snapshot unavailable.');}
   if(node.isConnected)setTimeout(()=>void cached(),10000);
  }
  async function update(action,id){
   if(pending||!node.isConnected)return;
   revision++;pending=true;controls();message.textContent=t('正在更新账本…','Updating ledger…');
   try{
    const d=await ask('read',{action,id});
    if(!node.isConnected)return;
    if(action==='disconnect'){apply({paused:true});message.textContent=t('已删除本机授权和快照。','Local authorization and snapshot deleted.');void lookup();return;}
    apply(action==='forget'?{paused:true}:d);
    message.textContent=d.snapshot||d.paused||action==='forget'?'':t('未找到股票账本。','No stock ledgers found.');
   }catch(e){
    message.textContent=errors[e.message]||t('未能更新账本，保留上次结果。','Refresh failed. Showing saved results.');
    if(e.message==='LEDGER_LIMITED'&&action==='open'&&opened)setTimeout(()=>void update('open'),4000);
    if(action==='switch')selector.selectedIndex=-1;
    if(action==='open'&&binding)freshness.textContent=t('更新失败，正在显示上次保存的账本。','Refresh failed. Showing the last saved ledger.');
   }finally{pending=false;controls();}
  }
  disconnect.onclick=()=>{if(confirm(t('删除本机授权和快照并停止更新？如需撤销上游授权，请前往同花顺。','Remove local tokens and snapshot and stop updates? Revoke provider access separately at HiThink.')))void update('disconnect');};
  forget.onclick=()=>void update('forget');
  resume.onclick=()=>void update('resume');
  selector.onchange=()=>void update('switch',selector.value);
  tabs.hidden=true;
  const authPanel=el('div',undefined,'conn-ledger-auth');authPanel.hidden=true;
  const authControls=el('div',undefined,'conn-actions');
  const authorize=el('button',t('连接同花顺','Connect HiThink'));authorize.type='button';authorize.className='primary';
  const refresh=el('button',t('检查连接状态','Check connection'));refresh.type='button';
  const external=el('a',t('在浏览器完成授权','Open authorization in browser'));external.target='_blank';external.rel='noopener noreferrer';external.hidden=true;
  const authStatus=el('p',undefined,'conn-status');authStatus.setAttribute('role','status');
  authControls.append(authorize,refresh,external);authPanel.append(authStatus,authControls);
  card.append(heading,info,actions,message);if(!portfolio)card.append(authPanel);card.append(freshness,tabs,report,extra);node.append(card);
  let pending=false, configured=false;
  let authBusy=false, authMode='not_connected', authAvailable=false, statusBusy=false, deadline=0, timer=0;
  const errors={
   LEDGER_AUTH_REQUIRED:t('账本授权失效或尚未完成，请重新完成同花顺授权。','Authorize this app again in HiThink.'),
   LEDGER_NOT_CONFIGURED:t('此部署没有独立的投资账本授权；同花顺行情密钥不适用。','No dedicated ledger authorization for this deployment. The market-data key cannot be used.'),
   LEDGER_SELECTION_EXPIRED:t('账本账户列表已过期，请重新读取。','The account selection expired. Reload the list.'),
   LEDGER_LIMITED:t('读取太频繁，请稍后重试。','Too many requests. Try again shortly.'),
  };
  function controls(){
   disconnect.disabled=pending||authBusy||statusBusy;
   forget.disabled=pending;
   resume.disabled=!configured||pending||authBusy;

   selector.disabled=pending||authBusy;
   authorize.disabled=pending||authBusy||statusBusy||authMode==='pending';
   refresh.disabled=authBusy||statusBusy;
  }
  async function ask(path,body){
   const options={mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(24000)};
   if(path==='snapshot')options.headers={'X-BP-Local':'1'};
   if(body)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   const r=await fetch('/api/v1/ledger/'+path,options);const d=await r.json();
   if(!r.ok)throw Error(d.error?.code||d.code||'');
   if(path!=='authorize'&&(d.source!=='HiThink Investment Ledger'||d.capability!=='synchronized_read_only'))throw Error();
   return d;
  }
  function safeURL(raw){
   if(typeof raw!=='string'||raw.length>8192)throw Error();
   const url=new URL(raw);
   if(url.origin!=='https://tzzb.10jqka.com.cn'||url.pathname!=='/oauth2/authorize'
      ||url.username||url.password||url.hash)throw Error();
   return url.href;
  }
  function clearAuthLink(){external.hidden=true;external.removeAttribute('href');}
  function clearAccounts(){selector.replaceChildren();wrap.hidden=true;}
  function setStatus(d){
   const previous=authMode;
   authAvailable=d.oauth_available===true;
   authMode=['not_connected','pending','connected','expired','error'].includes(d.authorization)?d.authorization:'not_connected';
   const renewable=authMode==='expired'&&d.can_refresh===true;
   configured=authMode==='connected'||renewable||(d.configured===true&&(!authAvailable||authMode==='not_connected'));
   disconnect.hidden=!authAvailable||!['connected','expired','pending'].includes(authMode);
   authPanel.hidden=!authAvailable;
   authorize.textContent=['connected','expired'].includes(authMode)?t('重新授权','Authorize again'):t('连接同花顺','Connect HiThink');
   const states={
    not_connected:t('固定连接：同花顺投资账本。连接时请在同花顺页面确认只读授权。','Fixed connection: HiThink Investment Ledger. Confirm read-only access on HiThink.'),
    pending:t('等待同花顺授权。完成后返回这里，也可以手动检查连接状态。','Waiting for HiThink authorization. Return here afterward, or check the connection manually.'),
    connected:t('投资账本已授权，凭据已加密保存。只读访问。','Ledger authorized. Credentials encrypted locally. Read-only access.'),
    expired:t('账本授权已过期，请重新授权。','Ledger authorization expired. Authorize again.'),
    error:t('未完成账本授权，请重新发起连接。','Ledger authorization did not complete. Try connecting again.'),
   };
   authStatus.textContent=renewable?t('服务将自动尝试续期。','Renewal is automatic.'):states[authMode];
   if(authMode!=='pending'){clearTimeout(timer);deadline=0;clearAuthLink();}
   else if(previous!=='pending'||!deadline){deadline=Date.now()+185000;}
   if(configured&&!opened){opened=true;void update('open');}
   if(!configured&&portfolio)message.textContent=authMode==='expired'?t('授权已过期，请在管理账本连接中重新授权。','Authorization expired. Reconnect in ledger settings.'):t('请在管理账本连接中完成授权。','Connect in ledger settings.');
   if(!portfolio&&!authAvailable&&!configured)message.textContent=errors.LEDGER_NOT_CONFIGURED;
   else if(message.textContent===errors.LEDGER_NOT_CONFIGURED)message.textContent='';
   controls();
  }
  async function lookup(){
   if(!node.isConnected||statusBusy||authBusy)return;
   clearTimeout(timer);statusBusy=true;controls();
   try{
    const d=await ask('status');if(node.isConnected)setStatus(d);
   }catch{
    if(node.isConnected)(authAvailable?authStatus:message).textContent=t('暂时无法确认连接。请稍后检查。','Could not verify the connection. Try checking again shortly.');
   }finally{
    statusBusy=false;controls();
    if(node.isConnected&&authMode==='pending'&&deadline>Date.now())timer=setTimeout(lookup,3000);
   }
  }
  async function connect(){
   if(!authAvailable||authBusy||statusBusy||pending||authMode==='pending')return;
   // Reserve a tab during the click gesture; never navigate until the URL is verified.
   let popup=null;
   try{popup=window.open('about:blank','_blank');if(popup)popup.opener=null;}catch{}
   opened=false;clearAuthLink();clearAccounts();authBusy=true;controls();
   authStatus.textContent=t('正在发起同花顺授权…','Starting HiThink authorization…');
   try{
    const d=await ask('authorize',{});const url=safeURL(d.url);
    if(!node.isConnected){popup?.close();return;}
    setStatus({configured:false,oauth_available:true,authorization:'pending'});
    let opened=false;
    if(popup&&!popup.closed){try{popup.location.replace(url);opened=true;}catch{popup.close();}}
    if(!opened){external.href=url;external.hidden=false;}
   }catch(e){
    try{popup?.close();}catch{}
    if(node.isConnected)authStatus.textContent=errors[e.message]||t('无法启动同花顺授权，请稍后重试。','Could not start HiThink authorization. Try again shortly.');
   }finally{
    authBusy=false;controls();
    if(node.isConnected&&authMode==='pending')timer=setTimeout(lookup,3000);
   }
  }

  function render(d,a){
   report.replaceChildren();
   const head=el('div',undefined,'conn-result-head');
   head.append(el('b',a.name||kinds[a.kind]),el('small',t('账本同步：','Ledger sync: ')+sync(d.last_sync_at)+' · '+t('读取：','Retrieved: ')+time(d.retrieved_at)));
   const total=el('p',t('账本资产：','Ledger assets: ')+known(d.assets)+' · '+t('账本负债：','Ledger liabilities: ')+known(d.liabilities)+t('（按账本口径）',' (as reported by the ledger)'));
   report.append(head,total);
   if(!d.holdings.length){report.append(el('p',t('该账本没有返回持仓行，不代表券商账户为空。','No holdings returned by this ledger. This does not establish an empty brokerage account.')));return;}
   const scroller=el('div',undefined,'conn-scroll'), table=el('table'),thead=el('thead'),headers=el('tr'),tbody=el('tbody');
   for(const title of [t('证券名称','Instrument'),t('数量','Quantity'),t('成本价','Cost'),t('账本报价','Ledger price'),t('市值','Market value')]){const th=el('th',title);th.scope='col';headers.append(th);}
   thead.append(headers);table.append(thead,tbody);
   for(const item of d.holdings){const tr=el('tr'),th=el('th',item.name||t('名称未提供','Name unavailable'));th.scope='row';tr.append(th);
    for(const value of [item.quantity,item.cost,item.last_price,item.market_value])tr.append(el('td',known(value)));
    tbody.append(tr);
   }
   scroller.append(table);report.append(scroller);
   window.BPDisplay.filterTable(table,[[0,t('证券名称','Security'),'search','name']],filters.positions??={});
  }
  authorize.addEventListener('click',()=>void connect());refresh.addEventListener('click',()=>void lookup());
  focusStatus=()=>{if(authMode==='pending'&&document.visibilityState==='visible')void lookup();};
  void cached().then(lookup);
 }
 let focusStatus=()=>{};
 const hook=()=>{
  if(!root.querySelector('[data-hithink-ledger]'))focusStatus=()=>{};
  root.querySelectorAll('[data-hithink-ledger]:not([data-hithink-mounted])').forEach(mount);
 };
 window.addEventListener('focus',()=>focusStatus());document.addEventListener('visibilitychange',()=>focusStatus());
 new MutationObserver(hook).observe(root,{childList:true,subtree:true});hook();
})();
