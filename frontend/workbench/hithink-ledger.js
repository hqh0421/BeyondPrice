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
 const sync=x=>typeof x==='string'?time(x)+(SYNC.test(x)&&!/([+-]\d{2}:\d{2}|Z)$/i.test(x)?t('（来源未注时区）',' (source time zone not provided)'):''):'—';
 function mount(node){
  node.dataset.hithinkMounted='true';
  const card=el('div',undefined,'conn-stage'), actions=el('div',undefined,'conn-actions'), report=el('div',undefined,'conn-results');
  const portfolio=node.hasAttribute('data-ledger-overview');
  const heading=el('h3',portfolio?t('已同步的股票账本','Synced stock ledger'):t('同花顺投资账本','HiThink Investment Ledger'));
  const info=el('p',t('只读取同花顺已经同步的账本账户与持仓，含手工记录；不是券商实时余额，不修改账本，不下单。','Read synced ledger accounts and holdings, including manual records. Not a live broker balance; no writes or orders.'));
  const message=el('p',undefined,'conn-status');message.setAttribute('role','status');
  const load=el('button',t('读取账本账户','Read ledger accounts'));load.type='button';load.disabled=true;
  const confirm=el('button',t('读取所选账本持仓','Read selected holdings'));confirm.type='button';confirm.hidden=true;confirm.className='primary';
  const selector=el('select');selector.setAttribute('aria-label',t('选择投资账本','Choose a ledger account'));
  const wrap=el('label');wrap.hidden=true;wrap.append(selector);
  const forget=el('button',t('停止更新并清除快照','Stop and clear snapshot'));
  forget.type='button';forget.hidden=true;
  actions.append(load,wrap,confirm,forget);
  const freshness=el('p',undefined,'conn-status');
  let revision=0,stamp='';
  async function cached(){
   if(!node.isConnected)return;
   const rev=revision;
   try{
    const d=await ask('snapshot');
    if(!node.isConnected)return;
    if(rev!==revision||pending){setTimeout(()=>void cached(),10000);return;}
    forget.hidden=!d.snapshot;
    freshness.textContent=d.stale?t('更新失败或已过期，请检查授权。','Stale or failed. Check authorization.'):d.snapshot?t('每 15 分钟更新已选账本。','Selected ledger refreshes every 15 minutes.'):'';
    if(!d.snapshot){report.replaceChildren();stamp='';}
    else if(stamp!==d.snapshot.retrieved_at||!report.childElementCount){
     stamp=d.snapshot.retrieved_at;render(d.snapshot,{name:d.snapshot.ledger_name||heading.textContent});
    }
   }catch{freshness.textContent=t('本机连接中断，快照可能已过期。','Local connection lost. Snapshot may be stale.');}
   if(node.isConnected)setTimeout(()=>void cached(),10000);
  }
  forget.onclick=async()=>{
   if(pending)return;
   pending=true;revision++;controls();
   try{await ask('read',{action:'forget'});clearAccounts();forget.hidden=true;freshness.textContent='';}
   catch{message.textContent=t('清除失败，请重试。','Could not clear. Retry.');}
   finally{pending=false;controls();}
  };
  const authPanel=el('div',undefined,'conn-ledger-auth');authPanel.hidden=true;
  const authControls=el('div',undefined,'conn-actions');
  const authorize=el('button',t('连接同花顺','Connect HiThink'));authorize.type='button';authorize.className='primary';
  const refresh=el('button',t('检查连接状态','Check connection'));refresh.type='button';
  const external=el('a',t('在浏览器完成授权','Open authorization in browser'));external.target='_blank';external.rel='noopener noreferrer';external.hidden=true;
  const authStatus=el('p',undefined,'conn-status');authStatus.setAttribute('role','status');
  authControls.append(authorize,refresh,external);authPanel.append(authStatus,authControls);
  card.append(heading,info,actions,message,authPanel,freshness,report);node.append(card);
  let pending=false, rows=[], configured=false;
  let authBusy=false, authMode='not_connected', authAvailable=false, statusBusy=false, deadline=0, timer=0;
  const errors={
   LEDGER_AUTH_REQUIRED:t('账本授权失效或尚未完成，请重新完成同花顺授权。','Authorize this app again in HiThink.'),
   LEDGER_NOT_CONFIGURED:t('此部署没有独立的投资账本授权；同花顺行情密钥不适用。','No dedicated ledger authorization for this deployment. The market-data key cannot be used.'),
   LEDGER_SELECTION_EXPIRED:t('账本账户列表已过期，请重新读取。','The account selection expired. Reload the list.'),
   LEDGER_LIMITED:t('读取太频繁，请稍后重试。','Too many requests. Try again shortly.'),
  };
  function controls(){
   forget.disabled=pending;
   load.disabled=!configured||pending||authBusy;
   confirm.disabled=!configured||!selector.value||pending||authBusy;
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
  function clearAccounts(){rows=[];selector.replaceChildren();wrap.hidden=confirm.hidden=true;report.replaceChildren();}
  function setStatus(d){
   const previous=authMode;
   authAvailable=d.oauth_available===true;
   authMode=['not_connected','pending','connected','expired','error'].includes(d.authorization)?d.authorization:'not_connected';
   const renewable=authMode==='expired'&&d.can_refresh===true;
   configured=authMode==='connected'||renewable||(d.configured===true&&(!authAvailable||authMode==='not_connected'));
   authPanel.hidden=!authAvailable;
   authorize.textContent=['connected','expired'].includes(authMode)?t('重新授权','Authorize again'):t('连接同花顺','Connect HiThink');
   const states={
    not_connected:t('固定连接：同花顺投资账本。连接时请在同花顺页面确认只读授权。','Fixed connection: HiThink Investment Ledger. Confirm read-only access on HiThink.'),
    pending:t('等待同花顺授权。完成后返回这里，也可以手动检查连接状态。','Waiting for HiThink authorization. Return here afterward, or check the connection manually.'),
    connected:t('投资账本已授权。选择一次账本后自动只读更新。','Ledger authorized. Select a ledger once for automatic read-only updates.'),
    expired:t('账本授权已过期，请重新授权。','Ledger authorization expired. Authorize again.'),
    error:t('未完成账本授权，请重新发起连接。','Ledger authorization did not complete. Try connecting again.'),
   };
   authStatus.textContent=renewable?t('访问令牌已过期；点击读取账本账户时尝试续期。','The access token expired. Reading accounts will attempt to renew it.'):states[authMode];
   if(authMode!=='pending'){clearTimeout(timer);deadline=0;clearAuthLink();}
   else if(previous!=='pending'||!deadline){deadline=Date.now()+185000;}
   if(!configured||previous!==authMode&&previous!=='not_connected')clearAccounts();
   if(!authAvailable&&!configured)message.textContent=errors.LEDGER_NOT_CONFIGURED;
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
   clearAuthLink();clearAccounts();authBusy=true;controls();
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
  function clear(){report.replaceChildren();message.textContent='';}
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
  }
  async function read(positions){
   if(pending||!configured)return;
   const chosen=rows.find(x=>x.id===selector.value);
   if(positions&&!chosen)return;
   revision++;pending=true;controls();message.textContent=t('正在读取同花顺账本…','Reading HiThink Investment Ledger…');
   try{
    const d=await ask('read',positions?{action:'positions',id:chosen.id}:{action:'accounts'});
    if(!node.isConnected)return;
    message.textContent='';
    if(positions){
     if(d.id!==chosen.id||!Array.isArray(d.holdings)||d.holdings.length>500||!d.holdings.every(x=>x&&typeof x==='object'))throw Error();
     render(d,chosen);forget.hidden=false;
    }else{
     if(!Array.isArray(d.accounts)||d.accounts.length>100||!d.accounts.every(a=>a&&Object.hasOwn(kinds,a.kind)&&/^[0-9a-f]{32}$/.test(a.id)))throw Error();
     rows=d.accounts;
     selector.replaceChildren(new Option(t('请选择账本','Choose a ledger'),''),...rows.map((a,i)=>{const opt=el('option',(a.name||kinds[a.kind]+' '+(i+1))+' · '+kinds[a.kind]);opt.value=a.id;return opt;}));
     wrap.hidden=confirm.hidden=!rows.length;
     if(!rows.length)message.textContent=t('投资账本没有返回可选的股票账本。','No stock ledger accounts were returned.');
    }
   }catch(e){if(node.isConnected){message.textContent=errors[e.message]||t('未取到可验证的账本数据，请稍后再试。','Could not verify ledger data. Try again later.');if(!positions||e.message==='LEDGER_SELECTION_EXPIRED'){rows=[];selector.replaceChildren();wrap.hidden=confirm.hidden=true;}if(e.message==='LEDGER_AUTH_REQUIRED')void lookup();}}
   finally{pending=false;controls();}
  }
  load.addEventListener('click',()=>void read(false));confirm.addEventListener('click',()=>void read(true));selector.addEventListener('change',()=>{controls();message.textContent='';});
  authorize.addEventListener('click',()=>void connect());refresh.addEventListener('click',()=>void lookup());
  focusStatus=()=>{if(authMode==='pending'&&document.visibilityState==='visible')void lookup();};
  void lookup();void cached();
 }
 let focusStatus=()=>{};
 const hook=()=>{
  if(!root.querySelector('[data-hithink-ledger]'))focusStatus=()=>{};
  root.querySelectorAll('[data-hithink-ledger]:not([data-hithink-mounted])').forEach(mount);
 };
 window.addEventListener('focus',()=>focusStatus());document.addEventListener('visibilitychange',()=>focusStatus());
 new MutationObserver(hook).observe(root,{childList:true,subtree:true});hook();
})();
