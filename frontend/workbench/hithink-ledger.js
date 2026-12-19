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
  const resume=el('button','恢复自动更新');resume.type='button';resume.hidden=true;
  actions.append(wrap);
  if(!portfolio)actions.append(forget,resume);
  const freshness=el('p',undefined,'conn-status');
  const tabs=el('div',undefined,'conn-actions'),extra=el('div',undefined,'conn-results');
  const sections={positions:'当前持仓',profit:'区间收益',calendar:'每日盈亏',closed:'清仓记录',history:'资金交易流水'};
  let binding=null,section='positions',stamp='',revision=0,opened=false;
  for(const [key,label] of Object.entries(sections)){
   const b=el('button',label);b.type='button';b.dataset.section=key;
   b.onclick=()=>void show(key,1);tabs.append(b);
  }
  function highlight(){
   for(const b of tabs.children){b.classList.toggle('primary',b.dataset.section===section);b.setAttribute('aria-pressed',String(b.dataset.section===section));}
   report.hidden=section!=='positions';extra.hidden=!report.hidden;
  }
  async function show(key,page){
   if(pending||!binding)return;
   section=key;highlight();extra.replaceChildren();
   if(key==='positions')return;
   pending=true;controls();extra.append(el('p','正在读取…'));
   try{
    const d=await ask('read',{action:'report',binding,section:key,page});
    if(!node.isConnected)return;
    extra.replaceChildren(el('p',d.start+' 至 '+d.end+' · '+(key==='history'?'每页 20 条 · 第 '+page+' 页':'账本口径')));
    const fields={stockName:'证券名称',stockCode:'证券代码',profit:'盈亏',totalProfit:'总盈亏',profitRate:'收益率',date:'日期',amount:'金额',price:'价格',quantity:'数量',fee:'费用',closeDate:'清仓日期',openDate:'建仓日期',dailyProfit:'当日盈亏',netValue:'净值',totalAsset:'资产',totalLiability:'负债',tradeDate:'交易日期',tradeType:'交易类型',tradeAmount:'交易金额',tradePrice:'成交价'};
    const scroller=el('div',undefined,'conn-scroll'),table=el('table');
    const days=d.entries.filter(([path,v])=>/^\d{4}-?\d{2}-?\d{2}$/.test(String(path.at(-1)))&&v!=null&&v!==''&&Number.isFinite(Number(v)));
    if(key==='calendar'&&days.length>1){
     const range=Math.max(...days.map(([,v])=>Math.abs(Number(v))),1);
     for(const [path,v] of days){
      const line=el('p',path.at(-1)+' '),meter=el('meter');meter.min=-range;meter.max=range;meter.value=Number(v);
      line.append(meter,document.createTextNode(' '+v));extra.append(line);
     }
    }
    if(!d.entries.length)extra.append(el('p','该区间未返回记录。'));
    let last='';
    for(const [path,value] of d.entries){
     const title=path.slice(0,-1).join(' / '),field=path.at(-1);
     if(title&&title!==last){const row=el('tr'),th=el('th',title);th.colSpan=2;row.append(th);table.append(row);}
     last=title;
     const row=el('tr');row.append(el('th',Object.hasOwn(fields,field)?fields[field]:String(field)),el('td',value==null||value===''?'—':String(value)));table.append(row);
    }
    scroller.append(table);extra.append(scroller);
    const nav=el('div',undefined,'conn-actions');
    for(const [n,label] of [[page-1,key==='history'?'上一页':'较新区间'],[page+1,key==='history'?'下一页':'较早区间']]){
     if(n<1||n>120||(key==='history'&&!d.entries.length&&n>page))continue;
     const b=el('button',label);b.type='button';b.onclick=()=>void show(key,n);nav.append(b);
    }
    extra.append(nav);
   }catch(e){extra.replaceChildren(el('p',errors[e.message]||'此项暂不可用，请稍后重试。'));}
   finally{pending=false;controls();}
  }
  function apply(d){
   forget.hidden=!d.snapshot;resume.hidden=!d.paused;
   const choices=d.choices||[];
   if(binding!==d.binding){
    section='positions';extra.replaceChildren();stamp='';binding=d.binding;
   }
   const selected=choices.find(a=>a.selected);
   if(document.activeElement!==selector||pending){
    selector.replaceChildren(...choices.map((a,i)=>new Option((a.name||'账本 '+(i+1))+' · '+kinds[a.kind],a.id,false,a.selected)));
    if(!selected)selector.selectedIndex=-1;
   }
   wrap.hidden=(choices.length<2&&!!selected)||!choices.length;
   freshness.textContent=d.paused?'已停止更新。可在管理账本连接中恢复。':d.stale?'更新失败，保留上次结果。请检查连接。':d.snapshot?'每 15 分钟更新 · 仅显示当前账本':'';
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
   catch{freshness.textContent='暂时无法读取本机快照。';}
   if(node.isConnected)setTimeout(()=>void cached(),10000);
  }
  async function update(action,id){
   if(pending||!node.isConnected)return;
   revision++;pending=true;controls();message.textContent='正在更新账本…';
   try{
    const d=await ask('read',{action,id});
    if(!node.isConnected)return;
    apply(action==='forget'?{paused:true}:d);
    message.textContent=d.snapshot||d.paused||action==='forget'?'':'未找到股票账本。';
   }catch(e){
    message.textContent=errors[e.message]||'未能更新账本，保留上次结果。';
    if(e.message==='LEDGER_LIMITED'&&action==='open'&&opened)setTimeout(()=>void update('open'),4000);
    if(action==='switch')selector.selectedIndex=-1;
    if(action==='open'&&binding)freshness.textContent='更新失败，正在显示上次保存的账本。';
   }finally{pending=false;controls();}
  }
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
   authPanel.hidden=!authAvailable;
   authorize.textContent=['connected','expired'].includes(authMode)?t('重新授权','Authorize again'):t('连接同花顺','Connect HiThink');
   const states={
    not_connected:t('固定连接：同花顺投资账本。连接时请在同花顺页面确认只读授权。','Fixed connection: HiThink Investment Ledger. Confirm read-only access on HiThink.'),
    pending:t('等待同花顺授权。完成后返回这里，也可以手动检查连接状态。','Waiting for HiThink authorization. Return here afterward, or check the connection manually.'),
    connected:t('投资账本已授权。已开启只读访问。','Ledger authorized. Read-only access enabled.'),
    expired:t('账本授权已过期，请重新授权。','Ledger authorization expired. Authorize again.'),
    error:t('未完成账本授权，请重新发起连接。','Ledger authorization did not complete. Try connecting again.'),
   };
   authStatus.textContent=renewable?t('服务将自动尝试续期。','Renewal is automatic.'):states[authMode];
   if(authMode!=='pending'){clearTimeout(timer);deadline=0;clearAuthLink();}
   else if(previous!=='pending'||!deadline){deadline=Date.now()+185000;}
   if(configured&&!opened){opened=true;void update('open');}
   if(!configured&&portfolio)message.textContent=authMode==='expired'?'授权已过期，请在管理账本连接中重新授权。':'请在管理账本连接中完成授权。';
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
