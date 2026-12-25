(() => {
'use strict';
const main=document.querySelector('#body');if(!main)return;
const t=window.BPDisplay.tr, stamp=window.BPDisplay.time, btc='BTC-USDT';
const names={'000001.SH':[t('上证指数','SSE Composite'),'XSHG'],'000300.SH':[t('沪深 300','CSI 300'),'XSHG'],'399006.SZ':[t('创业板指','ChiNext'),'XSHE']};
const H='https://www.federalreserve.gov/releases/h10/current/';
const macro={broad_usd:[t('广义美元指数','Broad U.S. dollar index'),'index_jan_2006_100',t('2006 年 1 月 = 100','January 2006 = 100'),H],us_real_10y:[t('美国 10 年期实际利率','U.S. 10-year real yield'),'percent','%','https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve'],usd_cny:[t('美元兑人民币','USD/CNY'),'cny_per_usd',t('人民币 / 美元','CNY per USD'),H]};
const ids=[...Object.keys(names),btc], cache=new Map(), mounts=new WeakMap();
let node=null, selected=ids[0], timer, request=null, generation=0, interestKey='', interestAt=0;
const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n;};
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x);
const num=x=>typeof x==='string'&&/^-?\d{1,31}(\.\d{1,30})?$/.test(x)?Number(x):null;
const tm=x=>Number.isFinite(Date.parse(x))?stamp(x):'—';
const fmt=(n,p=2)=>new Intl.NumberFormat(document.documentElement.lang,{maximumFractionDigits:p}).format(n);
const allowedIndexSources=new Set(['HiThink Financial-API','Tencent Quote','Sina Finance','Eastmoney']);
const entity=x=>x?.synthetic===false&&allowedIndexSources.has(x.source)&&x.market==='CN_A_INDEX';
function verify(k,d){
 if(k==='index'){
  if(!entity(d)||d.kind!=='index_snapshot'||!Array.isArray(d.items)||d.items.length!==3||new Set(d.items.map(x=>x?.thscode)).size!==3||!d.items.every(x=>Object.hasOwn(names,x?.thscode)&&x.venue===names[x.thscode][1]&&(x.status==='unavailable'||x.status==='reported'&&num(x.last_price)>0)))throw Error();
 }else if(k==='btc'){
  if(d?.synthetic!==false||d.source!=='OKX_PUBLIC'||d.venue!=='OKX'||d.product!=='SPOT'||d.instrument!==btc||d.currency!=='USDT'||d.kind!=='ticker'||!(num(d.last_price)>0)||!Number.isFinite(Date.parse(d.ticker_generated_at))||!['fresh','stale'].includes(d.freshness))throw Error();
 }else if(k==='macro'){
  if(d?.scope!=='local_latest_observations'||!Array.isArray(d.series)||d.series.length!==3||new Set(d.series.map(x=>x?.id)).size!==3||!d.series.every(x=>Object.hasOwn(macro,x?.id)&&x.unit===macro[x.id][1]&&x.source_url===macro[x.id][3]))throw Error();
 }else{
  const code=k.slice(6);
  if(!entity(d)||d.kind!=='index_daily'||d.thscode!==code||d.venue!==names[code][1]||d.interval!=='1d'||!Array.isArray(d.items)||d.items.length>46)throw Error();
  const rows=d.items.map(r=>{
   if(!day(r?.trading_date)||!['open','high','low','close'].every(q=>num(r[q])>0)||+r.low>Math.min(+r.open,+r.close)||+r.high<Math.max(+r.open,+r.close))throw Error();
   return {t:r.trading_date,o:r.open,h:r.high,l:r.low,c:r.close};
  });
  if(rows.some((r,i)=>i>0&&rows[i-1].t>=r.t))throw Error();
  const c=d.calendar_coverage;
  const calendar=c?.scope==='scheduled_exchange_sessions_only'&&c.venue===d.venue&&Array.isArray(c.candidate_missing_dates)&&Array.isArray(c.unexpected_dates)&&c.candidate_missing_dates.every(day)&&c.unexpected_dates.every(day)?{complete:c.coverage_complete===true,missing:c.candidate_missing_dates,unexpected:c.unexpected_dates}:null;
  return {rows,calendar,source:d.source,received_at:d.received_at};
 }
 return d;
}
const states={waiting:t('待获取','Waiting'),loading:t('正在更新','Updating'),failed:t('更新失败','Refresh failed'),
 disabled:t('未启用来源','Source disabled'),paused:t('自动更新暂停','Refresh paused'),stale:t('旧快照','Stale'),
 closed:t('休市快照','Closed-session snapshot'),unknown_calendar:t('交易日历未知','Calendar unknown'),
 snapshot:t('本机快照','Local snapshot'),offline:t('本机连接中断','Local connection lost')};
const status=k=>states[cache.get(k)?.state]||states.waiting;
const prior=t(' · 上次成功值',' · Last successful');
const retained=k=>cache.get(k)?.data&&['failed','stale','paused','offline','unknown_calendar'].includes(cache.get(k)?.state);
const sourceName=s=>({'HiThink Financial-API':t('同花顺','HiThink'),'Tencent Quote':t('腾讯行情','Tencent Quote'),
 'Sina Finance':t('新浪财经','Sina Finance'),Eastmoney:t('东方财富','Eastmoney'),OKX_PUBLIC:'OKX'}[s]||s||t('来源待确认','Source unconfirmed'));
const compact=n=>new Intl.NumberFormat(document.documentElement.lang,{notation:'compact',maximumFractionDigits:2}).format(n);
const sign=(n,p=2)=>n===null?'—':(n>0?'+':'')+fmt(n,p);
const sourceTime=(isBtc,d,item)=>!d?.data?'':isBtc?t('快照 ','Snapshot ')+tm(d.data.ticker_generated_at):
 (item?.cache_previous?item.cache_batch_at:d.data.provider_batch_at)?t('批次 ','Batch ')+tm(item?.cache_previous?item.cache_batch_at:d.data.provider_batch_at):
 t('接收 ','Received ')+tm(item?.cache_previous?item.cache_received_at:d.data.received_at);
function marketRow(id){
 const isBtc=id===btc,k=isBtc?'btc':'index',d=cache.get(k);
 const item=d?.data?.items?.find(x=>x.thscode===id), quote=isBtc?d?.data:item?.status==='reported'?item:null;
 const price=num(quote?.last_price),base=num(quote?.open_24h);
 const delta=isBtc&&base>0&&price>0?100*(price/base-1):isBtc?null:num(quote?.price_change_ratio_pct);
 const change=isBtc&&base>0&&price>0?price-base:isBtc?null:num(quote?.price_change);
 const volume=num(isBtc?quote?.volume_24h_btc:quote?.volume),turnover=num(isBtc?quote?.turnover_24h_usdt:quote?.turnover);
 const old=isBtc&&quote&&quote.freshness==='stale'; // Shared server snapshot state is the freshness authority.
 const state=item?.cache_previous?t('更新失败 · 上次值','Refresh failed · last value'):
  retained(k)?status(k)+prior:!d?.data?status(k):price===null?t('无有效报价','No valid quote'):
  d.state==='closed'?status(k):old?t('已过时','Stale'):isBtc?t('现货快照','Spot snapshot'):t('指数快照','Index snapshot');
 return {isBtc,k,d,quote,price,delta,change,volume,turnover,old,state,source:sourceName(isBtc?'OKX_PUBLIC':d?.data?.source),time:sourceTime(isBtc,d,item)};
}
function colour(node,delta){node.classList.toggle('is-up',delta>0);node.classList.toggle('is-down',delta<0);}
function paint(part='all'){
 const w=mounts.get(node);if(!w||!node.isConnected)return;
 if(['all','index','btc'].includes(part)){
  const prefs=window.BPDisplay.prefs;
  for(const id of ids){
   const m=w.cards[id],r=marketRow(id);
   m.button.setAttribute('aria-pressed',String(id===selected&&!r.isBtc));
   m.row.dataset.selected=String(id===selected&&!r.isBtc);
   m.price.textContent=r.price===null?'—':fmt(r.price)+(r.isBtc?' USDT':'');
   m.delta.textContent=r.delta===null?'—':sign(r.delta)+'%'+(r.isBtc?' · 24h':'');
   colour(m.delta,r.delta);
   m.status.textContent=r.state;
   m.detail.textContent=r.d?.data?r.source+' · '+r.time:'';
   m.detail.title=m.detail.textContent;
   m.volume.hidden=!prefs.volume;m.turnover.hidden=!prefs.turnover;
   m.volume.textContent=r.volume===null?'—':compact(r.volume)+' '+(r.isBtc?'BTC':t('股','shares'));
   m.volume.title=r.volume===null?'':fmt(r.volume,6)+' '+(r.isBtc?'BTC':t('股','shares'));
   m.turnover.textContent=r.turnover===null?'—':compact(r.turnover)+' '+(r.isBtc?'USDT':'CNY');
   m.turnover.title=r.turnover===null?'':fmt(r.turnover,6)+' '+(r.isBtc?'USDT':'CNY');
   if(r.isBtc&&r.quote?.market_alert_check==='unavailable')m.status.textContent+=' · '+t('提醒检查失败','Alert evaluation unavailable');
  }
  w.volHead.hidden=!prefs.volume;w.turnHead.hidden=!prefs.turnover;
  const r=marketRow(selected),n=names[selected][0];
  w.summaryName.textContent=n+' · '+selected;
  w.summaryPrice.textContent=r.price===null?'—':fmt(r.price);
  w.summaryDelta.textContent=r.delta===null?'—':sign(r.delta)+'%'+(r.change===null?'':'  ·  '+sign(r.change));
  colour(w.summaryDelta,r.delta);
  w.summaryStatus.textContent=r.state;
  w.summaryTime.textContent=r.d?.data?r.source+' · '+r.time:'';
  w.summaryVolume.hidden=!prefs.volume;w.summaryTurnover.hidden=!prefs.turnover;
  w.summaryVolume.textContent=t('成交量 ','Volume ')+(r.volume===null?'—':fmt(r.volume,2)+' '+t('股','shares'));
  w.summaryTurnover.textContent=t('成交额 ','Turnover ')+(r.turnover===null?'—':fmt(r.turnover,2)+' CNY');
 }
 if(part==='all'||part==='macro'){
  const src=cache.get('macro');
  for(const [id,[, ,unit]] of Object.entries(macro)){
   const item=src?.data?.series.find(x=>x.id===id),m=w.stats[id];
   const n=item&&['available','stale'].includes(item.status)&&day(item.observation_date)?num(item.value):null;
   m.price.textContent=n===null?'—':fmt(n,4)+(unit==='%'?'%':'');
   m.unit.textContent=unit==='%'?'%':unit;
   m.observed.textContent=n===null?'—':item.observation_date;
   m.released.textContent=day(item?.release_date)?item.release_date:'—';
   m.detail.textContent=n===null?(src?.data?t('暂无观测','No observation'):status('macro')):
    (item.cache_previous?t('更新失败 · 上次值','Refresh failed · last value'):retained('macro')?status('macro')+prior:
     item.status==='stale'?t('较早观测','Older observation'):t('已返回','Reported'));
   m.detail.title=item?.cache_received_at?t('上次读取 ','Last retrieved ')+tm(item.cache_received_at):'';
  }
  if(w.macroStamp)w.macroStamp.textContent=src?.data?t('采集于 ','Retrieved ')+tm(src.data.retrieved_at)+' · '+status('macro'):status('macro');
 }
 if(part==='all'||part==='daily:'+selected){
  const k='daily:'+selected,d=cache.get(k),close=d?.data?.rows.at(-1);
  const label=close?t('最近收盘 ','Last close ')+close.t+' · '+fmt(+close.c)+' · '+sourceName(d.data.source)+' · '+t('读取 ','Retrieved ')+tm(d.data.received_at)+(retained(k)?' · '+status(k)+prior:''):
   d?.data?t('无可用日线','No bars'):status(k);
  const plotKey=JSON.stringify([selected,d?.data?.rows,d?.data?.calendar,window.BPDisplay.prefs.chart,window.BPDisplay.prefs.ma5,window.BPDisplay.prefs.ma20]);
  if(w.plotKey===plotKey&&w.plot.querySelector('.bp-terminal-plot-source')){
   w.plot.querySelector('.bp-terminal-plot-source').textContent=label;return;
  }
  w.plotKey=plotKey;w.plot.replaceChildren();
  const bar=el('div',undefined,'bp-terminal-plot-heading');
  bar.append(el('h3',names[selected][0]+t(' · 日K',' · Daily bars')),el('span',t('已结束交易日','Closed sessions'),'bp-terminal-mode'));
  w.plot.append(bar,el('p',label,'sub bp-terminal-plot-source'));
  if(close&&window.BPMarketChart){
   const chart=el('div');chart.innerHTML=window.BPMarketChart.render(d.data.rows,{btc:false,calendar:d.data.calendar,volumeUnit:null,turnoverUnit:null,terminal:true});w.plot.append(chart);
  }else{
   const empty=el('p',t('等待已确认的日线数据，缺失时不绘制模拟走势。','Waiting for confirmed daily bars. Missing data never becomes a simulated chart.'),'bp-terminal-chart-empty');
   w.plot.append(empty);
  }
 }
}
const visible=()=>!!node?.isConnected&&!document.hidden;
const keys=['index','btc','macro',...Object.keys(names).map(k=>'daily:'+k)];
function wanted(){
 const section=active();
 return section==='overview'?{section,index:selected}:section==='macro'?{section}:null;
}
function schedule(){
 clearTimeout(timer);if(!visible())return;
 const next=JSON.stringify(wanted());timer=setTimeout(cycle,next!==interestKey?100:5000);
}
async function cycle(){
 if(!visible()||request)return;
 const body=wanted(),key=JSON.stringify(body),version=generation,ctl=new AbortController();request=ctl;
 const timeout=setTimeout(()=>ctl.abort('timeout'),8000);
 try{
  if(body&&(key!==interestKey||Date.now()-interestAt>=30000)){
   const r=await fetch('/api/v1/market-cache-interest',{method:'POST',headers:{'X-BP-Local':'1','Content-Type':'application/json'},
    body:JSON.stringify(body),mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:ctl.signal});
   if(!r.ok)throw Error();interestKey=key;interestAt=Date.now();
  }else if(!body)interestKey=key;
  const r=await fetch('/api/v1/market-cache',{headers:{'X-BP-Local':'1'},mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:ctl.signal});
  if(!r.ok)throw Error();const payload=await r.json();
  if(version!==generation||ctl.signal.aborted)return;
  if(payload.version!==1||!payload.entries||typeof payload.entries!=='object')throw Error();
  for(const k of keys){
   const row=payload.entries[k],prev=cache.get(k);
   if(!row||!Object.hasOwn(states,row.state))throw Error();
   const data=row.data===null?null:verify(k,row.data);
   const entry={data,state:row.state};
   if(JSON.stringify(entry)===JSON.stringify(prev))continue;
   cache.set(k,entry);paint(k);
   if(k==='btc'&&data&&row.state==='snapshot'&&data.retrieved_at!==prev?.data?.retrieved_at)
    document.dispatchEvent(new CustomEvent('bp:market-btc-snapshot',{detail:data}));
  }
 }catch{
  if(version!==generation||ctl.signal.aborted&&ctl.signal.reason!=='timeout')return;
  for(const k of keys){
   const prev=cache.get(k);
   if(prev?.state==='offline')continue;
   cache.set(k,{data:prev?.data??null,state:'offline'});paint(k);
  }
  // Retry local service with usual cadence, not a tight retry loop.
  interestKey=key;interestAt=0;
 }finally{
  clearTimeout(timeout);if(request===ctl)request=null;
  if(visible())schedule();
 }
}
const active=()=>node?.closest('[data-page-sections]')?.querySelector('[data-section-tab][aria-selected=true]')?.dataset.sectionTab;
function mount(root){
 const cards={},stats={};
 const table=el('table',undefined,'bp-terminal-quote-table');
 table.setAttribute('aria-label',t('指数与现货报价','Index and spot quotes'));
 const head=el('thead'),headers=el('tr');
 const labels=[t('市场 / 标的','Market / instrument'),t('最新价','Last'),t('涨跌幅','Change'),t('成交量','Volume'),t('成交额','Turnover'),t('状态 / 来源','Status / source')];
 const th=labels.map((label,i)=>{const c=el('th',label,i>0&&i<5?'bp-terminal-num':'');c.scope='col';headers.append(c);return c;});
 th[3].classList.add('bp-terminal-optional');th[4].classList.add('bp-terminal-optional');th[5].classList.add('bp-terminal-source-col');
 head.append(headers);table.append(head);
 const list=el('tbody');
 for(const id of ids){
  const row=el('tr'),isBtc=id===btc,nameCell=el('th'),button=el('button',undefined,'bp-board-symbol');
  nameCell.scope='row';button.type='button';if(isBtc){button.dataset.boardBtc='';button.setAttribute('aria-label',t('查看 BTC/USDT 现货','Open BTC/USDT spot quotes'));}else button.dataset.boardIndex=id;
  const code=el('small',isBtc?t('OKX 现货 · 24h','OKX spot · 24h'):id);
  button.append(el('span',isBtc?'BTC/USDT':names[id][0],'bp-board-name'),code);
  const price=el('td','—','bp-terminal-num bp-board-last'),delta=el('td','—','bp-terminal-num bp-board-delta');
  const volume=el('td','—','bp-terminal-num bp-terminal-optional'),turnover=el('td','—','bp-terminal-num bp-terminal-optional');
  const provenance=el('td',undefined,'bp-terminal-source-col'),status=el('span',undefined,'bp-terminal-source-state'),detail=el('small',undefined,'bp-terminal-source-time');
  provenance.append(status,detail);nameCell.append(button);row.append(nameCell,price,delta,volume,turnover,provenance);list.append(row);
  button.addEventListener('click',()=>{if(isBtc){document.dispatchEvent(new CustomEvent('bp:market-select-btc'));return;}selected=id;paint();cycle();});
  row.addEventListener('click',e=>{if(!e.target.closest('button'))button.click();});
  cards[id]={row,button,price,delta,volume,turnover,status,detail};
 }
 table.append(list);
 const quotePanel=el('section',undefined,'bp-terminal-panel bp-terminal-market-list'),quoteHead=el('div',undefined,'bp-terminal-panel-heading');
 quoteHead.append(el('h2',t('市场横截面','Market snapshot')),el('span',t('本机快照 · 非逐笔 · 独立比较基准','Local snapshot · Not tick-by-tick · independent baselines'),'bp-terminal-mode'));
 quotePanel.append(quoteHead,table);
 const chartPanel=el('section',undefined,'bp-terminal-panel bp-terminal-chart-panel');
 const summary=el('div',undefined,'bp-terminal-summary'),primary=el('div'),meta=el('div',undefined,'bp-terminal-summary-meta');
 const summaryName=el('h2'),summaryPrice=el('strong','—'),summaryDelta=el('span','—','bp-board-delta'),summaryStatus=el('span',undefined,'bp-terminal-tag');
 const price=el('div',undefined,'bp-terminal-hero-price');price.append(summaryPrice,el('span',t('点','pts'),'bp-terminal-unit'),summaryDelta);
 primary.append(summaryName,price);const summaryTime=el('p',undefined,'sub'),summaryVolume=el('span'),summaryTurnover=el('span');
 const metrics=el('div',undefined,'bp-terminal-summary-metrics');metrics.append(summaryVolume,summaryTurnover);
 meta.append(summaryStatus,summaryTime,metrics);summary.append(primary,meta);
 const plot=el('section',undefined,'bp-board-plot');chartPanel.append(summary,plot);
 const macroTable=el('table',undefined,'bp-terminal-macro-table');
 macroTable.setAttribute('aria-label',t('全球宏观观察','Global macro observations'));
 const mh=el('thead'),mr=el('tr');for(const label of [t('指标','Indicator'),t('最新观测','Latest observation'),t('单位','Unit'),t('观察日','Observed'),t('发布日期','Released'),t('状态','Status')]){const col=el('th',label);col.scope='col';mr.append(col);}mh.append(mr);macroTable.append(mh);
 const mb=el('tbody'),macroLabels=[t('最新观测','Latest observation'),t('单位','Unit'),t('观察日','Observed'),t('发布日期','Released'),t('状态','Status')];
 for(const [id,[name,,,url]] of Object.entries(macro)){
  const row=el('tr'),title=el('th'),link=el('a',name,'bp-board-name');title.scope='row';link.href=url;link.target='_blank';link.rel='noopener noreferrer';
  title.append(link);const price=el('td','—','bp-terminal-num'),unit=el('td'),observed=el('td','—'),released=el('td','—'),detail=el('td');
  [price,unit,observed,released,detail].forEach((cell,i)=>cell.dataset.label=macroLabels[i]);
  row.append(title,price,unit,observed,released,detail);mb.append(row);stats[id]={price,unit,observed,released,detail};
 }
 macroTable.append(mb);
 root.classList.add('bp-market-board','bp-terminal-overview');root.append(quotePanel,chartPanel);
 const data=root.closest('[data-page-sections]')?.querySelector('[data-market-macro]');
 data?.classList.add('bp-market-board');
 let macroStamp=null;
 if(data){const panel=el('section',undefined,'bp-terminal-panel'),header=el('div',undefined,'bp-terminal-panel-heading');header.append(el('h2',t('全球宏观观察','Global macro observations')),el('span',t('日度 · 非即时汇率','Daily · not live FX'),'bp-terminal-mode'));macroStamp=el('p',undefined,'sub bp-terminal-plot-source');panel.append(header,macroStamp,macroTable);data.append(panel);}
 mounts.set(root,{cards,stats,plot,macroStamp,volHead:th[3],turnHead:th[4],summaryName,summaryPrice,summaryDelta,summaryStatus,summaryTime,summaryVolume,summaryTurnover});
}
function pause(){clearTimeout(timer);generation++;request?.abort();request=null;interestKey='';interestAt=0;}
function scan(){
 const target=main.querySelector('[data-market-board]');if(node===target)return;
 node=target;if(!target){pause();return;}
 if(!mounts.has(node))mount(node);
 paint();cycle();
}
document.addEventListener('bp:live-settings-changed',()=>{pause();cache.clear();if(visible()){paint();cycle();}});
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();else{paint();cycle();}});
main.addEventListener('bp:page-section',e=>{if(e.detail.group==='market'){paint();cycle();}});
new MutationObserver(scan).observe(main,{childList:true,subtree:true});scan();
})();
