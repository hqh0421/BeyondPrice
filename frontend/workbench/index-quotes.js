(() => {
 'use strict';
 const t=window.BPDisplay.tr;
 const names={
  '000001.SH':t('上证指数','SSE Composite'),
  '000300.SH':t('沪深 300','CSI 300'),
  '399006.SZ':t('创业板指','ChiNext Index')
 };
 const expectedVenue={'000001.SH':'XSHG','000300.SH':'XSHG','399006.SZ':'XSHE'};
 const time=x=>typeof x==='string'?window.BPDisplay.time(x):'—';
 const decimal=x=>typeof x==='string'&&/^-?\d{1,31}(?:\.\d{1,30})?$/.test(x)?x:null;
 const date=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x);
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
 const url='https://fuyao.aicubes.cn/docs/api-reference/a-share-index/';
 const msg=code=>code===429?t('查询过于频繁，请稍后再试。','Too many requests. Try later.'):code===503?t('指数行情源暂不可用，或未配置同花顺行情。','Index source unavailable or not configured.'):code===403?t('当前同花顺密钥未获指数数据授权。','This HiThink key is not authorized for index data.'):t('本次未取得可核验的指数数据。','No verifiable index data returned.');
 const allowedSources=new Set(['HiThink Financial-API','Tencent Quote','Sina Finance','Eastmoney']);
 async function request(suffix){
  const r=await fetch('/api/v1/'+suffix,{credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(8000)});
  if(!r.ok)throw Error(String(r.status));
  const d=await r.json();
  if(d?.synthetic!==false||!allowedSources.has(d.source)||d.market!=='CN_A_INDEX')throw Error();
  return d;
 }
 function mount(node){
  node.dataset.indexMounted='true';
  const frame=el('section',undefined,'pro-card corporate-card');
  const header=el('header'), intro=el('div'), controls=el('div',undefined,'official-controls');
  intro.append(el('h2',t('A 股代表指数','A-share benchmarks')),el('p',t('上证、沪深 300 和创业板。同花顺快照批次时间不等于每只指数的更新时间，不标作实时。','SSE Composite, CSI 300 and ChiNext. HiThink batch time is not a timestamp for each index.'),'sub'));
  const source=el('a',t('同花顺指数数据口径','HiThink index data documentation'));source.href=url;source.target='_blank';source.rel='noopener noreferrer';
  const button=el('button',t('读取指数快照','Read index snapshots'),'outline');button.type='button';
  controls.append(button);header.append(intro,controls);
  const quotes=el('div');
  const scope=el('p',undefined,'sub');scope.setAttribute('role','status');
  const history=el('div',undefined,'official-output');history.setAttribute('aria-live','polite');
  frame.append(header,quotes,scope,history,source);node.append(frame);
  let reading=false, generation=0;
  async function hist(symbol){
   const requestId=++generation;
   history.textContent=t('正在读取日线…','Loading daily bars…');
   try {
    const d=await request('index-daily?symbol='+encodeURIComponent(symbol));
    if(!node.isConnected||requestId!==generation)return;
    if(d.kind!=='index_daily'||d.thscode!==symbol||d.venue!==expectedVenue[symbol]||d.interval!=='1d'||!Array.isArray(d.items)||d.items.length>46)throw Error();
    const rows=d.items.map(r=>{
     if(!date(r?.trading_date)||!['open','high','low','close'].every(k=>decimal(r[k])&&Number(r[k])>0))throw Error();
     return {t:r.trading_date,o:r.open,h:r.high,l:r.low,c:r.close};
    });
    if(rows.some((r,i)=>i>0&&rows[i-1].t>=r.t))throw Error();
    const h=el('h3',names[symbol]+t(' · 日线',' · Daily bars'));
    const detail=el('p',t('最近约 45 个自然日，不含当天；指数没有复权口径。','Approximately 45 calendar days, excluding today; no adjustment applies to indices.'),'sub');
    history.replaceChildren(h,detail);
    if(!rows.length){history.append(el('p',t('未返回日线。','No daily bars returned.'),'sub'));return;}
    const c=d.calendar_coverage;
    const calendar=c?.scope==='scheduled_exchange_sessions_only'&&c.venue===d.venue&&c.coverage_complete===true&&Array.isArray(c.candidate_missing_dates)&&Array.isArray(c.unexpected_dates)&&c.candidate_missing_dates.every(date)&&c.unexpected_dates.every(date)?{complete:true,missing:c.candidate_missing_dates,unexpected:c.unexpected_dates}:null;
    if(window.BPMarketChart){
     const chartHost=el('div');
     chartHost.innerHTML=window.BPMarketChart.render(rows,{btc:false,calendar,volumeUnit:null,turnoverUnit:null});
     history.append(chartHost);
    }
    const recent=rows.at(-1);
    history.append(el('p',t('最近收盘：','Last close: ')+recent.c+' · '+recent.t,'sub'));
   }catch(e){if(node.isConnected&&requestId===generation)history.textContent=msg(Number(e.message));}
  }
  button.addEventListener('click',async()=>{
   if(reading)return;
   ++generation;
   reading=true;button.disabled=true;quotes.replaceChildren();history.replaceChildren();scope.textContent=t('正在读取…','Loading…');
   try {
    const d=await request('index-quotes');
    if(!node.isConnected)return;
    if(d.kind!=='index_snapshot'||!Array.isArray(d.items)||d.items.length!==3||new Set(d.items.map(x=>x?.thscode)).size!==3)throw Error();
    if(!d.items.every(x=>Object.hasOwn(names,x?.thscode)&&expectedVenue[x.thscode]===x.venue&&['reported','unavailable'].includes(x.status)&&(x.status!=='reported'||decimal(x.last_price)&&Number(x.last_price)>0)))throw Error();
    const table=el('table'), head=el('thead'), columns=el('tr'), data=el('tbody'), holder=el('div',undefined,'official-table');
    for(const caption of [t('指数','Index'),t('快照点位','Snapshot level'),t('涨跌幅','Change'),t('成交量（股）','Volume (shares)'),t('成交额（元）','Turnover (CNY)'),t('历史','History')]){
     const cell=el('th',caption);cell.scope='col';columns.append(cell);
    }
    for(const r of d.items){
     const row=el('tr'), label=el('th',names[r.thscode]);label.scope='row';row.append(label);
     const delta=decimal(r.price_change_ratio_pct);
     for(const v of [decimal(r.last_price), delta===null?null:delta+'%', decimal(r.volume), decimal(r.turnover)])row.append(el('td',v??'—'));
     const cell=el('td'), action=el('button',t('看日线','Daily bars'),'outline');action.type='button';action.addEventListener('click',()=>void hist(r.thscode));cell.append(action);row.append(cell);data.append(row);
    }
    head.append(columns);table.append(head,data);holder.append(table);quotes.replaceChildren(holder);
    const srcLabel={'HiThink Financial-API':t('同花顺批次：','HiThink batch: '),'Tencent Quote':t('腾讯备源：','Tencent standby: '),'Eastmoney':t('东财备源：','Eastmoney standby: '),'Sina Finance':t('新浪备源：','Sina standby: ')}[d.source]||t('来源：','Source: ');
    scope.textContent=srcLabel+time(d.provider_batch_at??d.received_at)+t(' · 获取：',' · Retrieved: ')+time(d.received_at);
    button.textContent=t('刷新指数快照','Refresh index snapshots');
   }catch(e){if(node.isConnected)scope.textContent=msg(Number(e.message));}
   finally{reading=false;button.disabled=false;}
  });
 }
 const body=document.querySelector('#body');if(!body)return;
 const draw=()=>body.querySelectorAll('[data-index-quotes]:not([data-index-mounted])').forEach(mount);
 new MutationObserver(draw).observe(body,{subtree:true,childList:true});draw();
})();
