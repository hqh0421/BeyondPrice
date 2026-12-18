'use strict';
window.MakeInlineMarket=function({body,page,rerender,navigate}){
 const pages={chat:'AI 投研',profile:'标的档案',market:'市场',watch:'观察清单'};
 const stock=/^\d{6}\.(SH|SZ)$/;
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const watchKey='beyondprice.real-workbench.watch.v1';
 const watch=new Set();
 try{
  const saved=JSON.parse(localStorage.getItem(watchKey));
  if(Array.isArray(saved))for(const x of saved.slice(0,20))if(typeof x==='string'&&(x==='BTC-USDT'||stock.test(x)))watch.add(x);
 }catch{}
 let nextStockStart=0,suspended=false,restoreReport=false;
 let kind='stock',symbol='',input='',request=null,round=0,results={},loading=false,report=false,validation='';
 const stop=()=>{round++;request?.abort();request=null;loading=false;results={};report=false;};
 const name=()=>kind==='crypto'?'OKX · BTC/USDT 现货':symbol||'A 股';
 const currency=()=>kind==='crypto'?'USDT':'CNY';
 const usable=x=>x!==''&&x!==null&&x!==undefined&&Number.isFinite(Number(x))&&Number(x)>0;
 function scope(action,v,target){
  if(v?.synthetic!==false)return false;
  if(action==='btc_spot')return v.source==='OKX_PUBLIC'&&v.venue==='OKX'&&v.product==='SPOT'&&v.instrument==='BTC-USDT'&&v.currency==='USDT'&&v.interval==='1H'&&Array.isArray(v.bars);
  return v.source==='HiThink Financial-API'&&v.instrument_id===target&&v.market==='CN_A'&&v.venue===(target.endsWith('.SH')?'XSHG':'XSHE')&&v.currency==='CNY'&&(
    action==='a_quote'?v.kind==='quote'&&['reported','no_quote'].includes(v.quote_state):v.kind==='daily'&&v.interval==='1d'&&v.adjust==='none'&&Array.isArray(v.items));
 }
 async function one(action,target,signal){
  try{
   if(action!=='btc_spot'){
    const delay=Math.max(0,nextStockStart-Date.now());
    if(delay)await new Promise(resolve=>{
     const done=()=>{clearTimeout(timer);signal.removeEventListener('abort',done);resolve();};
     const timer=setTimeout(done,delay);signal.addEventListener('abort',done,{once:true});
    });
    if(signal.aborted)return {error:'请求已取消'};
    nextStockStart=Date.now()+1100;
   }
   const response=await fetch('/api/v1/live/query',{method:'POST',credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify(action==='btc_spot'?{action}:{action,symbol:target}),signal});
   if(!response.ok)return {error:'官方数据暂不可用'};
   const data=await response.json();
   return scope(action,data,target)?{data}:{error:'返回的标的或口径不符，未展示'};
  }catch(e){return {error:'未能读取官方数据'};}
 }
 async function load(){
  stop();
  if(!pages[page()]||kind==='stock'&&!stock.test(symbol))return;
  const token=round, target=symbol, actions=kind==='crypto'?['btc_spot']:['a_quote','a_daily'];
  request=new AbortController(); const {signal}=request;loading=true;paint();
  const pairs=[];for(const a of actions){if(signal.aborted)return;pairs.push([a,await one(a,target,signal)]);}
  if(token!==round||signal.aborted||!pages[page()])return;
  results=Object.fromEntries(pairs);loading=false;request=null;paint();
 }
 function rows(v){
  if(!v)return [];
  const isCrypto=v.product==='SPOT';
  const entry=isCrypto?v.bars:v.items;
  if(!Array.isArray(entry))return [];
  const seen=new Map();
  for(const r of entry.slice(-120)){
   const t=isCrypto?r?.bar_end_at:r?.trading_date;
   if(typeof t!=='string'||!Number.isFinite(Date.parse(t))||isCrypto&&r?.confirmation!=='1'||!usable(r?.close))continue;
   seen.set(t,{t,c:r.close,o:r.open,h:r.high,l:r.low});
  }
  return [...seen.values()].sort((a,b)=>Date.parse(a.t)-Date.parse(b.t)).slice(-30);
 }
 function graph(rs,btc){
  if(rs.length<2)return '';
  const prices=rs.map(r=>Number(r.c)),min=Math.min(...prices),max=Math.max(...prices),span=max-min||1;
  const points=rs.map((r,i)=>[10+620*i/(rs.length-1),116-100*(Number(r.c)-min)/span]);
  const segments=[];
  for(let i=0;i<rs.length;i++){
   if(!i||(btc&&Date.parse(rs[i].t)-Date.parse(rs[i-1].t)!==3600000))segments.push([]);
   segments.at(-1).push(points[i]);
  }
  return '<svg class="official-chart" viewBox="0 0 640 128" role="img" aria-label="最近收盘价，缺失小时不连线"><path class="official-grid" d="M10 16H630M10 66H630M10 116H630"/>'+segments.flatMap(seg=>[
   '<polyline fill="none" vector-effect="non-scaling-stroke" points="'+seg.map(p=>p.join(',')).join(' ')+'"/>',
   '<circle r="2.5" cx="'+seg[0][0]+'" cy="'+seg[0][1]+'"/>'
  ]).join('')+'</svg><p class="sub">展示 '+rs.length+' 条收盘记录 · '+esc(rs[0].t)+' 至 '+esc(rs.at(-1).t)+'</p>';
 }
 function stale(v){return v?.stale===true||v?.freshness==='stale';}
 function label(v){
  return '<p class="sub">来源：'+(v.product==='SPOT'?'OKX 官方公开行情':'同花顺 Financial-API')+' · 获取于 '+esc(v.received_at??v.retrieved_at)+(v.provider_batch_at?' · 提供商批次 '+esc(v.provider_batch_at):'')+'</p>'+
   (stale(v)?'<p class="official-warn">'+(v.fallback_source==='last_good_memory'?'同一标的的上次官方数据，非实时':'最近闭合 K 线已偏旧，非实时')+'</p>':'');
 }
 function series(v,rs,btc){
  if(!v)return '';
  const headings=btc?'已闭合 1 小时现货 K 线（USDT）':'不复权日 K 线（CNY）';
  return '<section class="pro-card"><h2>'+headings+'</h2>'+label(v)+(btc?(v.gaps?.length?'<p class="official-warn">返回序列有缺口，不画跨缺口连线，也不据此给出连续涨跌。</p>':''):'<p class="sub">不含当天；没有历史时点可用性证明，不能直接用作回测证据。</p>')+
  (rs.length?graph(rs,btc)+'<div class="official-table"><table><thead><tr><th scope="col">'+(btc?'收盘时间':'交易日')+'</th><th scope="col">开</th><th scope="col">高</th><th scope="col">低</th><th scope="col">收</th></tr></thead><tbody>'+rs.slice().reverse().map(r=>'<tr>'+[r.t,r.o,r.h,r.l,r.c].map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>':'<p>官方接口没有返回可展示的收盘记录。</p>')+'</section>';
 }
 function paint(){
  const out=body.querySelector('#official-output');if(!out)return;
  const btc=kind==='crypto',q=results.a_quote?.data,v=results[btc?'btc_spot':'a_daily']?.data,rs=rows(v),valid=btc||stock.test(symbol);
  const errors=Object.entries(results).filter(([,x])=>x.error).map(([a,x])=>'<p>'+(a==='a_quote'?'报价':a==='a_daily'?'日线':'现货小时线')+'：'+esc(x.error)+'。</p>').join('');
  const summary=report?(q?.quote_state==='reported'&&usable(q.last_price)?'<p>官方返回的最近报价：'+esc(q.last_price)+' '+currency()+'。'+(stale(q)?'这是先前取得的报价。':'没有可验证的单标的时间戳。')+'</p>':'')+
   (rs.length?'<p>官方返回 '+rs.length+' 条可展示的收盘记录；最后一条为 '+esc(rs.at(-1).t)+'，收盘价 '+esc(rs.at(-1).c)+' '+currency()+'。'+(stale(v)?'该序列已经偏旧。':'')+'</p>':'')+
   (!rs.length&&!(q?.quote_state==='reported'&&usable(q.last_price))?'<p>缺少可用官方数据，不能给出摘要。</p>':''):'';
  out.innerHTML='<p role="status" class="sub">'+esc(validation||(loading?'正在读取官方数据…':!valid?'输入实际 A 股代码后读取。':''))+'</p>'+errors+
   (q?'<section class="pro-card"><h2>官方报价</h2>'+label(q)+(q.quote_state==='reported'&&usable(q.last_price)?'<p><strong>'+esc(q.last_price)+' CNY</strong></p>':'<p>该代码暂无有效报价，不推断停牌或休市。</p>')+'<p class="sub">批次时间不是单只股票的报价时间；不标记为实时。</p></section>':'')+
   (page()==='chat'&&valid?'<section class="pro-card"><h2>行情研究摘要</h2><p class="sub">只根据当前官方报价和已收 K 线生成固定格式摘要。无大模型、财报、投资判断或历史会话保存。</p><button type="button" class="outline" data-official="report" '+(loading?'disabled':'')+'>生成行情摘要</button>'+summary+'</section>':'')+
   series(v,rs,btc);
 }
 function watchTools(){
  const current=kind==='crypto'?'BTC-USDT':symbol;
  return '<section class="pro-card official-watch"><h2>我的自选</h2><p class="sub">只在此浏览器保存标的代码，不保存提供商行情。</p>'+
   (current?'<button type="button" class="outline" data-official="save-watch">'+(watch.has(current)?'移出自选':'加入自选')+'</button>':'')+
   '<div class="official-controls">'+[...watch].map(x=>'<button type="button" class="outline" data-official="open-watch" data-symbol="'+esc(x)+'" aria-pressed="'+(x===current)+'">'+esc(x)+'</button>').join('')+'</div>'+
   (!watch.size?'<p class="sub">还没有自选。先打开标的，再加入自选。</p>':'')+'</section>';
 }
 function rail(){
  const out=document.querySelector('[data-real-watch]');if(!out)return;
  const current=kind==='crypto'?'BTC-USDT':symbol;
  out.innerHTML=watch.size?[...watch].map(x=>'<button type="button" data-official="rail-watch" data-symbol="'+esc(x)+'" aria-pressed="'+(x===current)+'"><span><b>'+esc(x)+'</b><small>'+(x==='BTC-USDT'?'OKX 现货':'A 股')+'</small></span></button>').join(''):'<p class="sub">还没有自选。</p>';
 }
 function draw(){
  const p=page();
  if(!pages[p]){if(!suspended){restoreReport=report;stop();suspended=true;}return false;}
  body.innerHTML='<div class="official-workspace"><header class="pro-title"><div class="eyebrow">'+pages[p]+' · 官方数据</div><h1 id="official-title" tabindex="-1">'+esc(name())+'</h1><p class="sub">'+(p==='profile'?'当前档案只包含报价和历史行情；公司基本面和财报尚未接入。':p==='chat'?'先选择研究标的，再核对报价与收盘记录。开放问答与研报尚未接入。':'只显示官方来源的同一标的行情。')+'</p></header>'+
   '<div class="official-controls"><div class="toggle" aria-label="市场"><button type="button" data-official="stock" aria-pressed="'+(kind==='stock')+'">A 股</button><button type="button" data-official="crypto" aria-pressed="'+(kind==='crypto')+'">加密货币</button></div>'+
   (kind==='stock'?'<form id="official-stock-form"><label for="official-symbol">交易所代码</label><input id="official-symbol" aria-describedby="official-stock-help" autocomplete="off" maxlength="9" placeholder="如 600000.SH" value="'+esc(input)+'"><button type="submit" class="outline">打开标的</button><span id="official-stock-help" class="sub">代码含交易所后缀</span></form>':'')+
   ((kind==='crypto'||stock.test(symbol))?'<button type="button" class="outline" data-official="refresh">刷新行情</button>':'')+'</div>'+(p==='watch'?watchTools():'')+'<div id="official-output" class="official-output"></div></div>';
  paint();
  if(suspended){suspended=false;const prior=restoreReport;restoreReport=false;load();report=prior;paint();}
  return true;
 }
 body.addEventListener('input',e=>{if(e.target.id==='official-symbol')input=e.target.value;});
 body.addEventListener('submit',e=>{
  if(e.target.id!=='official-stock-form')return;
  e.preventDefault();const next=input.trim().toUpperCase();
  if(!stock.test(next)){validation='请输入 6 位数字加 .SH 或 .SZ。';paint();return;}
  validation='';symbol=next;input=next;stop();rerender();load();body.querySelector('#official-title')?.focus();
 });
 function select(key){kind=key==='BTC-USDT'?'crypto':'stock';if(kind==='stock')symbol=input=key;validation='';stop();}
 document.addEventListener('click',e=>{
  const b=e.target.closest('[data-official]');if(!b)return;
  switch(b.dataset.official){
   case 'stock':case 'crypto':if(kind!==b.dataset.official){kind=b.dataset.official;validation='';stop();rerender();load();body.querySelector('[data-official="'+kind+'"]')?.focus();}break;
   case 'save-watch':{
    const key=kind==='crypto'?'BTC-USDT':symbol;if(!key)return;
    const willRemove=watch.has(key);if(!willRemove&&watch.size>=20){validation='每个浏览器最多保存 20 个标的。';paint();return;}
    const proposed=willRemove?[...watch].filter(x=>x!==key):[...watch,key];
    try{localStorage.setItem(watchKey,JSON.stringify(proposed));}catch{validation='浏览器无法保存自选。';paint();return;}
    validation='';if(willRemove)watch.delete(key);else watch.add(key);rerender();body.querySelector('[data-official="save-watch"]')?.focus();break;
   }
   case 'rail-watch':case 'open-watch':{
    const key=b.dataset.symbol;if(!watch.has(key))return;
    const wasSuspended=suspended;select(key);
    if(b.dataset.official==='rail-watch'){restoreReport=false;navigate('profile');}else rerender();
    if(!wasSuspended)load();
    break;
   }
   case 'refresh':validation='';load();break;
   case 'report':report=true;paint();body.querySelector('[data-official="report"]')?.focus();break;
  }
 });
 document.addEventListener('bp:live-settings-changed',()=>{stop();if(pages[page()]&&!suspended)load();});
 return {draw,rail};
};
