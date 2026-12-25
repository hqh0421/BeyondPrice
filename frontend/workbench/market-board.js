(() => {
'use strict';
const main=document.querySelector('#body');if(!main)return;
const t=window.BPDisplay.tr, stamp=window.BPDisplay.time, btc='BTC-USDT';
const names={'000001.SH':[t('上证指数','SSE Composite'),'XSHG'],'000300.SH':[t('沪深 300','CSI 300'),'XSHG'],'399006.SZ':[t('创业板指','ChiNext'),'XSHE']};
const H='https://www.federalreserve.gov/releases/h10/current/';
const macro={broad_usd:[t('广义美元指数','Broad U.S. dollar index'),'index_jan_2006_100',t('2006 年 1 月 = 100','January 2006 = 100'),H],us_real_10y:[t('美国 10 年期实际利率','U.S. 10-year real yield'),'percent','%','https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve'],usd_cny:[t('美元兑人民币','USD/CNY'),'cny_per_usd',t('人民币 / 美元','CNY per USD'),H]};
const ids=[...Object.keys(names),btc], cache=new Map(), requests=new Map(), mounts=new WeakMap();
let node=null, selected=ids[0], timer, gate=0;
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
  return {rows,calendar,source:d.source};
 }
 return d;
}
const status=k=>{const e=cache.get(k)?.error;return e===429?t('来源限流','Rate limited'):e===403?t('来源未授权','Not authorized'):e?t('暂无可用数据','Data unavailable'):t('正在加载…','Loading…');};
const prior=t(' · 上次成功值',' · Last successful');
const sourceName=s=>({'HiThink Financial-API':t('同花顺','HiThink'),'Tencent Quote':t('腾讯行情','Tencent Quote'),
 'Sina Finance':t('新浪财经','Sina Finance'),Eastmoney:t('东方财富','Eastmoney'),OKX_PUBLIC:'OKX'}[s]||s||t('来源待确认','Source unconfirmed'));
const compact=n=>new Intl.NumberFormat(document.documentElement.lang,{notation:'compact',maximumFractionDigits:2}).format(n);
const sign=(n,p=2)=>n===null?'—':(n>0?'+':'')+fmt(n,p);
const sourceTime=(isBtc,d)=>!d?.data?'':isBtc?t('快照 ','Snapshot ')+tm(d.data.ticker_generated_at):
 d.data.provider_batch_at?t('批次 ','Batch ')+tm(d.data.provider_batch_at):t('接收 ','Received ')+tm(d.data.received_at);
function marketRow(id){
 const isBtc=id===btc,k=isBtc?'btc':'index',d=cache.get(k);
 const item=d?.data?.items?.find(x=>x.thscode===id), quote=isBtc?d?.data:item?.status==='reported'?item:null;
 const price=num(quote?.last_price),base=num(quote?.open_24h);
 const delta=isBtc&&base>0&&price>0?100*(price/base-1):isBtc?null:num(quote?.price_change_ratio_pct);
 const change=isBtc&&base>0&&price>0?price-base:isBtc?null:num(quote?.price_change);
 const volume=num(isBtc?quote?.volume_24h_btc:quote?.volume),turnover=num(isBtc?quote?.turnover_24h_usdt:quote?.turnover);
 const old=isBtc&&quote&&(quote.freshness==='stale'||Date.now()-Date.parse(quote.ticker_generated_at)>=60000);
 const state=d?.error&&d.data?t('上次成功','Last successful'):price===null?(d?.data?t('无有效报价','No valid quote'):status(k)):
  old?t('已过时','Stale'):isBtc?t('现货快照','Spot snapshot'):t('指数快照','Index snapshot');
 return {isBtc,k,d,quote,price,delta,change,volume,turnover,old,state,source:sourceName(isBtc?'OKX_PUBLIC':d?.data?.source),time:sourceTime(isBtc,d)};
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
    (src?.error?t('上次成功','Last successful'):item.status==='stale'?t('较早观测','Older observation'):t('已返回','Reported'));
  }
 }
 if(part==='all'||part==='daily:'+selected){
  const k='daily:'+selected,d=cache.get(k),close=d?.data?.rows.at(-1);
  w.plot.replaceChildren();
  const bar=el('div',undefined,'bp-terminal-plot-heading');
  bar.append(el('h3',names[selected][0]+t(' · 日K',' · Daily bars')),el('span',t('已结束交易日','Closed sessions'),'bp-terminal-mode'));
  w.plot.append(bar,el('p',close?t('最近收盘 ','Last close ')+close.t+' · '+fmt(+close.c)+' · '+sourceName(d.data.source)+(d.error?prior:''):
   d?.data?t('无可用日线','No bars'):cache.get('index')?.error?status('index'):status(k),'sub bp-terminal-plot-source'));
  if(close&&window.BPMarketChart){
   const chart=el('div');chart.innerHTML=window.BPMarketChart.render(d.data.rows,{btc:false,calendar:d.data.calendar,volumeUnit:null,turnoverUnit:null,terminal:true});w.plot.append(chart);
  }else{
   const empty=el('p',t('等待已确认的日线数据，缺失时不绘制模拟走势。','Waiting for confirmed daily bars. Missing data never becomes a simulated chart.'),'bp-terminal-chart-empty');
   w.plot.append(empty);
  }
 }
}
const visible=()=>!!node?.isConnected&&!document.hidden;
async function get(k,path,ttl,body){
 const prev=cache.get(k);if(!visible()||requests.has(k)||(prev?.until??0)>Date.now())return;
 const c=new AbortController(), timeout=setTimeout(()=>c.abort('timeout'),k==='macro'?18000:9000);requests.set(k,c);
 try{
  const r=await fetch('/api/v1/'+path,{signal:c.signal,mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
  if(!r.ok){void r.body?.cancel().catch(()=>{});throw Error(String(r.status));}
  const d=verify(k,await r.json());if(c.signal.aborted)return;
  cache.set(k,{data:d,until:Date.now()+ttl});
  if(k==='btc')document.dispatchEvent(new CustomEvent('bp:market-btc-snapshot',{detail:d}));
 }catch(e){
  if(c.signal.aborted&&c.signal.reason!=='timeout')return;
  const error=Number(e.message)||502;cache.set(k,{data:prev?.data,error,until:Date.now()+(error===403?300000:60000)});
 }finally{
  clearTimeout(timeout);if(requests.get(k)===c)requests.delete(k);
  if(k==='index'||k.startsWith('daily:'))gate=Math.max(gate,Date.now()+1350);
  if(!c.signal.aborted||c.signal.reason==='timeout'){paint(k);if(k==='index'&&cache.get(k)?.error)paint('daily:'+selected);}
  schedule();
 }
}
const clock=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Shanghai',weekday:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
function openHours(){
 const p=Object.fromEntries(clock.formatToParts(Date.now()).map(x=>[x.type,x.value])), m=+p.hour*60+ +p.minute;
 return !['Sat','Sun'].includes(p.weekday)&&(m>=575&&m<690||m>=780&&m<900);
}
const stockBusy=()=>[...requests.keys()].some(k=>k==='index'||k.startsWith('daily:'));
function schedule(){
 clearTimeout(timer);if(!visible())return;
 const now=Date.now(), at=[];
 const section=active();
 for(const k of section==='macro'?['macro']:section==='overview'?['btc']:[])if(!requests.has(k))at.push(cache.get(k)?.until??now);
 const i=cache.get('index');
 if(section==='overview'&&!stockBusy()&&(!i||i.error||openHours()))at.push(Math.max(gate,i?.until??now));
 if(section==='overview'&&!stockBusy()&&i?.data&&!i.error&&selected!==btc)at.push(Math.max(gate,cache.get('daily:'+selected)?.until??now));
 if(at.length)timer=setTimeout(cycle,Math.max(50,Math.min(...at)-now));
}
function cycle(){
 if(!visible())return;
 const section=active();
 if(section==='macro'){void get('macro','global-context',900000);schedule();return;}
 if(section!=='overview'){schedule();return;}
 const now=Date.now(), i=cache.get('index');
 if(!stockBusy()&&now>=gate){
  if((!i||i.error||openHours())&&(i?.until??0)<=now)void get('index','index-quotes',60000);
  else if(i?.data&&!i.error&&selected!==btc)void get('daily:'+selected,'index-daily?symbol='+encodeURIComponent(selected),900000);
 }
 void get('btc','live/query',60000,{action:'btc_ticker'});schedule();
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
 quoteHead.append(el('h2',t('市场横截面','Market snapshot')),el('span',t('非逐笔 · 独立比较基准','Not tick-by-tick · independent baselines'),'bp-terminal-mode'));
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
 if(data){const panel=el('section',undefined,'bp-terminal-panel'),header=el('div',undefined,'bp-terminal-panel-heading');header.append(el('h2',t('全球宏观观察','Global macro observations')),el('span',t('日度 · 非即时汇率','Daily · not live FX'),'bp-terminal-mode'));panel.append(header,macroTable);data.append(panel);}
 mounts.set(root,{cards,stats,plot,volHead:th[3],turnHead:th[4],summaryName,summaryPrice,summaryDelta,summaryStatus,summaryTime,summaryVolume,summaryTurnover});
}
function pause(){clearTimeout(timer);for(const c of requests.values())c.abort();requests.clear();}
function scan(){
 const target=main.querySelector('[data-market-board]');if(node===target)return;
 node=target;if(!target){pause();return;}
 if(!mounts.has(node))mount(node);
 paint();cycle();
}
document.addEventListener('bp:live-settings-changed',()=>{pause();cache.clear();gate=0;if(visible()){paint();cycle();}});
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();else{paint();cycle();}});
main.addEventListener('bp:page-section',e=>{if(e.detail.group==='market'){paint();cycle();}});
new MutationObserver(scan).observe(main,{childList:true,subtree:true});scan();
})();
