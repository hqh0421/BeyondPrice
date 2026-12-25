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
function paint(part='all'){
 const w=mounts.get(node);if(!w||!node.isConnected)return;
 if(['all','index','btc'].includes(part)){
  for(const id of ids){
   const m=w.cards[id], isBtc=id===btc, k=isBtc?'btc':'index', d=cache.get(k);
   m.button.setAttribute('aria-pressed',String(id===selected));
   const item=d?.data?.items?.find(x=>x.thscode===id), quote=isBtc?d?.data:item?.status==='reported'?item:null;
   const price=num(quote?.last_price), base=num(quote?.open_24h);
   const delta=isBtc&&base>0&&price>0?100*(price/base-1):isBtc?null:num(quote?.price_change_ratio_pct);
   m.price.textContent=price===null?'—':fmt(price)+(isBtc?' USDT':'');
   m.delta.textContent=delta===null?(price===null?(d?.data?t('暂无报价','No quote'):status(k)):'—'):(delta>0?'+':'')+fmt(delta)+'%'+(isBtc?' · 24h':'');
   m.delta.classList.toggle('is-up',delta>0);m.delta.classList.toggle('is-down',delta<0);
   const prefs=window.BPDisplay.prefs, volume=num(isBtc?quote?.volume_24h_btc:quote?.volume), turnover=num(isBtc?quote?.turnover_24h_usdt:quote?.turnover);
   m.amounts.hidden=!(prefs.volume||prefs.turnover);
   m.amounts.textContent=[prefs.volume?t('量 ','Vol ')+(volume===null?'—':fmt(volume,2)+' '+(isBtc?'BTC':t('股','shares'))):'',prefs.turnover?t('额 ','Turnover ')+(turnover===null?'—':fmt(turnover,2)+' '+(isBtc?'USDT':'CNY')):''].filter(Boolean).join(' · ');
   m.detail.textContent=(isBtc?'OKX':d?.data?.source??t('指数','Index'))+(d?.data?' · '+(isBtc?tm(d.data.ticker_generated_at):d.data.provider_batch_at?t('批次 ','Batch ')+tm(d.data.provider_batch_at):t('接收 ','Received ')+tm(d.data.received_at)):'')+(d?.error&&d.data?prior:'')+(isBtc&&quote&&(quote.freshness==='stale'||Date.now()-Date.parse(quote.ticker_generated_at)>90000)?t(' · 已过时',' · Stale'):'')+(isBtc&&quote?.market_alert_check==='unavailable'?t(' · 提醒检查失败',' · Alert evaluation unavailable'):'');
  }
 }
 if(part==='all'||part==='macro'){
  const src=cache.get('macro');
  for(const [id,[,,unit]] of Object.entries(macro)){
   const item=src?.data?.series.find(x=>x.id===id), m=w.stats[id];
   const n=item&&['available','stale'].includes(item.status)&&day(item.observation_date)?num(item.value):null;
   m.price.textContent=n===null?'—':fmt(n,4)+(unit==='%'?'%':'');
   m.detail.textContent=n===null?(src?.data?t('暂无观测','No observation'):status('macro')):(unit==='%'?'':unit+' · ')+t('观测 ','Observed ')+item.observation_date+(day(item.release_date)?t(' · 发布 ',' · Released ')+item.release_date:'')+(item.status==='stale'?t(' · 较早',' · Older'):'')+(src?.error?prior:'');
  }
 }
 if(part==='all'||part==='daily:'+selected){
  w.plot.hidden=selected===btc;if(selected===btc){w.plot.replaceChildren();return;}
  const k='daily:'+selected, d=cache.get(k), close=d?.data?.rows.at(-1);
  w.plot.replaceChildren(el('h3',names[selected][0]+t(' · 日线',' · Daily bars')));
  w.plot.append(el('p',close?t('最近收盘 ','Last close ')+close.t+' · '+fmt(+close.c)+' · '+d.data.source+(d.error?prior:''):d?.data?t('无可用日线','No bars'):cache.get('index')?.error?status('index'):status(k),'sub'));
  if(close&&window.BPMarketChart){const chart=el('div');chart.innerHTML=window.BPMarketChart.render(d.data.rows,{btc:false,calendar:d.data.calendar,volumeUnit:null,turnoverUnit:null});w.plot.append(chart);}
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
 const grid=el('div',undefined,'bp-board-grid'), cards={}, stats={}, plot=el('section',undefined,'bp-board-plot');
 plot.setAttribute('aria-live','polite');
 for(const id of ids){
  const button=el('button',undefined,'bp-board-card');button.type='button';if(id===btc)button.dataset.boardBtc='';else button.dataset.boardIndex=id;
  const price=el('strong','—'),delta=el('span',undefined,'bp-board-delta'),detail=el('small'),amounts=el('small');
  button.append(el('span',id===btc?'BTC/USDT':names[id][0],'bp-board-name'),price,delta,amounts,detail);grid.append(button);
  button.addEventListener('click',()=>{selected=id;paint();if(id===btc)document.dispatchEvent(new CustomEvent('bp:market-select-btc'));else cycle();});
  cards[id]={button,price,delta,detail,amounts};
 }
 const mg=el('div',undefined,'bp-board-grid bp-board-macro');
 for(const [id,[name,,,url]] of Object.entries(macro)){
  const card=el('article',undefined,'bp-board-card'),link=el('a',name,'bp-board-name'),price=el('strong','—'),detail=el('small');link.href=url;link.target='_blank';link.rel='noopener noreferrer';card.append(link,price,detail);mg.append(card);stats[id]={price,detail};
 }
 root.classList.add('bp-market-board');root.append(el('h2',t('市场概览','Market overview')),el('p',t('进入即加载。A 股为已配置来源快照，BTC 为 OKX 现货快照；均非逐笔实时。','Loads automatically. Index snapshots and OKX spot snapshots are not live trade ticks.'),'sub'),grid,plot);
 const data=root.closest('[data-page-sections]')?.querySelector('[data-market-macro]');
 data?.classList.add('bp-market-board');
 data?.append(el('h2',t('全球宏观背景','Global macro context')),el('p',t('日度数据，非即时汇率；各指标观测日期可能不同。','Daily data, not live FX. Observation dates may differ.'),'sub'),mg);
 mounts.set(root,{cards,stats,plot});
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
