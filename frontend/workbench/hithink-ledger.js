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
  const heading=el('h3',t('同花顺投资账本','HiThink Investment Ledger'));
  const info=el('p',t('只读取同花顺已经同步的账本账户与持仓，含手工记录；不是券商实时余额，不修改账本，不下单。','Read synced ledger accounts and holdings, including manual records. Not a live broker balance; no writes or orders.'));
  const message=el('p',undefined,'conn-status');message.setAttribute('role','status');
  const load=el('button',t('读取账本账户','Read ledger accounts'));load.type='button';load.disabled=true;
  const confirm=el('button',t('读取所选账本持仓','Read selected holdings'));confirm.type='button';confirm.hidden=true;confirm.className='primary';
  const selector=el('select');selector.setAttribute('aria-label',t('选择投资账本','Choose a ledger account'));
  const wrap=el('label');wrap.hidden=true;wrap.append(selector);
  actions.append(load,wrap,confirm);
  card.append(heading,info,actions,message,report);node.append(card);
  let pending=false, rows=[], configured=false;
  const errors={
   LEDGER_AUTH_REQUIRED:t('账本授权失效或尚未完成，请重新完成同花顺授权。','Authorize this app again in HiThink.'),
   LEDGER_NOT_CONFIGURED:t('此部署没有独立的投资账本授权；同花顺行情密钥不适用。','No dedicated ledger authorization for this deployment. The market-data key cannot be used.'),
   LEDGER_SELECTION_EXPIRED:t('账本账户列表已过期，请重新读取。','The account selection expired. Reload the list.'),
   LEDGER_LIMITED:t('读取太频繁，请稍后重试。','Too many requests. Try again shortly.'),
  };
  function controls(){load.disabled=!configured||pending;confirm.disabled=!selector.value||pending;selector.disabled=pending;}
  async function ask(path,body){
   const options={mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(24000)};
   if(body)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   const r=await fetch('/api/v1/ledger/'+path,options);const d=await r.json();
   if(!r.ok)throw Error(d.error?.code||d.code||'');
   if(d.source!=='HiThink Investment Ledger'||d.capability!=='synchronized_read_only')throw Error();
   return d;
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
   clear();pending=true;controls();message.textContent=t('正在读取同花顺账本…','Reading HiThink Investment Ledger…');
   try{
    const d=await ask('read',positions?{action:'positions',id:chosen.id}:{action:'accounts'});
    if(!node.isConnected)return;
    message.textContent='';
    if(positions){
     if(d.id!==chosen.id||!Array.isArray(d.holdings)||d.holdings.length>500||!d.holdings.every(x=>x&&typeof x==='object'))throw Error();
     render(d,chosen);
    }else{
     if(!Array.isArray(d.accounts)||d.accounts.length>100||!d.accounts.every(a=>a&&Object.hasOwn(kinds,a.kind)&&/^[0-9a-f]{32}$/.test(a.id)))throw Error();
     rows=d.accounts;
     selector.replaceChildren(...rows.map((a,i)=>{const opt=el('option',(a.name||kinds[a.kind]+' '+(i+1))+' · '+kinds[a.kind]);opt.value=a.id;return opt;}));
     wrap.hidden=confirm.hidden=!rows.length;
     if(!rows.length)message.textContent=t('投资账本没有返回可选的股票账本。','No stock ledger accounts were returned.');
    }
   }catch(e){if(node.isConnected){message.textContent=errors[e.message]||t('未取到可验证的账本数据，请稍后再试。','Could not verify ledger data. Try again later.');if(!positions||e.message==='LEDGER_SELECTION_EXPIRED'){rows=[];selector.replaceChildren();wrap.hidden=confirm.hidden=true;}}}
   finally{pending=false;controls();}
  }
  load.addEventListener('click',()=>void read(false));confirm.addEventListener('click',()=>void read(true));selector.addEventListener('change',clear);
  void ask('status').then(d=>{if(!node.isConnected)return;configured=d.configured===true;controls();if(!configured)message.textContent=errors.LEDGER_NOT_CONFIGURED;})
   .catch(()=>{if(node.isConnected)message.textContent=t('暂时无法确认本机账本配置。','Could not read local ledger settings.');});
 }
 const hook=()=>root.querySelectorAll('[data-hithink-ledger]:not([data-hithink-mounted])').forEach(mount);
 new MutationObserver(hook).observe(root,{childList:true,subtree:true});hook();
})();
