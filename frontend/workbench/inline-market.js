'use strict';
window.MakeInlineMarket=function({body,page,rerender,navigate}){
 const pages={chat:window.BPDisplay.copy('AI 投研'),profile:window.BPDisplay.copy('标的档案'),market:window.BPDisplay.copy('市场'),watch:window.BPDisplay.copy('观察清单')};
 const annual={a_income:window.BPDisplay.copy('利润表'),a_balance:window.BPDisplay.copy('资产负债表'),a_cash:window.BPDisplay.copy('现金流量表'),a_notices:window.BPDisplay.copy('公告')};
 const quarterly={a_income_quarterly:window.BPDisplay.copy('季度利润表'),a_balance_quarterly:window.BPDisplay.copy('季度资产负债表'),a_cash_quarterly:window.BPDisplay.copy('季度现金流量表')};
 const events={a_dragon_tiger:window.BPDisplay.copy('龙虎榜'),a_stock_news:window.BPDisplay.copy('个股新闻')};
 const corporate={...annual,...quarterly,...events};
 const corpKinds={a_income:'income',a_balance:'balance',a_cash:'cash',a_notices:'notices',a_income_quarterly:'income',a_balance_quarterly:'balance',a_cash_quarterly:'cash'};
 const labels={operating_income:window.BPDisplay.copy('营业收入'),operating_costs:window.BPDisplay.copy('营业成本'),operating_profit:window.BPDisplay.copy('营业利润'),net_profit:window.BPDisplay.copy('净利润'),parent_holder_net_profit:window.BPDisplay.copy('归母净利润'),basic_eps:window.BPDisplay.copy('基本每股收益（元/股）'),assets_total:window.BPDisplay.copy('资产总计'),cash:window.BPDisplay.copy('货币资金'),accounts_receivable:window.BPDisplay.copy('应收账款'),total_debt:window.BPDisplay.copy('负债合计'),holder_equity_total:window.BPDisplay.copy('股东权益合计'),act_cash_flow_net:window.BPDisplay.copy('经营现金流量净额'),invest_cash_flow_net:window.BPDisplay.copy('投资现金流量净额'),financing_cash_flow_net:window.BPDisplay.copy('筹资现金流量净额'),pay_fixed_assets_etc_cash:window.BPDisplay.copy('购建长期资产支付现金'),cash_equivalents_net_addition:window.BPDisplay.copy('现金及等价物净增加额')};
 const t=window.BPDisplay.tr;
 const stamp=window.BPDisplay.time;
 const stock=/^\d{6}\.(SH|SZ)$/;
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const saved=window.BPWorkspace.get('watch'), watch=new Set(saved.symbols), names=new Map(Object.entries(saved.names));
 const validName=n=>typeof n==='string'&&n.length<=48&&/[\u3400-\u9fff]/u.test(n);
 let watchFilter='all', watchIndex=0, adding=false, addMarket='stock', watchQuery='',  notice='', undo=null;
 const currentKey=()=>kind==='crypto'?'BTC-USDT':symbol;
 const research=window.MakeAIResearch?.();
 const isCryptoKey=k=>k==='BTC-USDT';
 const displayName=k=>isCryptoKey(k)?window.BPDisplay.copy('比特币'):names.get(k)||window.BPDisplay.copy('简称待确认');

 const venueLabel=k=>isCryptoKey(k)?window.BPDisplay.copy('OKX · 现货'):k.endsWith('.SH')?window.BPDisplay.copy('沪市 A 股'):window.BPDisplay.copy('深市 A 股');
 const focusAction=action=>body.querySelector('[data-official="'+action+'"]')?.focus();
 const labelAttempts=new Map();let labelsBusy=false,labelTimer=0;
 function queueLabels(){
  if(labelTimer||labelsBusy||loading||corporateRequest||baoRequest||stockSearchRequest)return;
  const keys=[...new Set([kind==='stock'?symbol:'',...(page()==='market'&&marketSection!=='instrument'&&!drawer()?.open?[]:watch)])].filter(k=>stock.test(k)&&!names.has(k)&&Date.now()-(labelAttempts.get(k)||0)>300000).slice(0,20);
  if(!keys.length)return;
  labelTimer=setTimeout(async()=>{
   labelTimer=0;if(loading||corporateRequest||baoRequest||stockSearchRequest)return;
   const wanted=keys.filter(k=>(watch.has(k)||k===symbol)&&!names.has(k));if(!wanted.length)return;
   labelsBusy=true;for(const k of wanted)labelAttempts.set(k,Date.now());
   let batchAccepted=false;
   try{
    const res=await fetch('/api/v1/ticker-labels',{method:'POST',credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbols:wanted}),signal:AbortSignal.timeout(12000)});
    if(!res.ok)return;const v=await res.json();if(v?.source!=='HiThink Financial-API'||v.market!=='CN_A'||v.synthetic!==false||!Array.isArray(v.items))return;
    for(const row of v.items){if(wanted.includes(row?.symbol)&&validName(row.name))names.set(row.symbol,row.name);}
    batchAccepted=true;persistNames();rail();paintDrawer();
    paintTerminalWatch(true);
    for(const row of body.querySelectorAll('.bp-list-row')){const k=row.querySelector('[data-symbol]')?.dataset.symbol;if(!k)continue;
     row.querySelector('.bp-identity b').textContent=displayName(k);row.querySelector('.bp-row-actions [data-official="open-watch"]').setAttribute('aria-label',window.BPDisplay.copy('查看 ')+displayName(k)+window.BPDisplay.copy(' 档案'));row.querySelector('[data-official="remove-watch"]').setAttribute('aria-label',window.BPDisplay.copy('移除 ')+displayName(k));}
    if(pages[page()]&&page()!=='watch'&&kind==='stock'&&symbol){const title=body.querySelector(page()==='market'?'[data-market-instrument-name]':'#official-title');if(title)title.textContent=displayName(symbol);}
   }catch{}finally{labelsBusy=false;if(batchAccepted)queueLabels();}
  },Math.max(40,nextStockStart-Date.now()+40));
 }
 function persist(list){
  if(!persistNames(list)){notice=window.BPDisplay.copy('当前浏览器无法保存，请检查存储权限后重试。');return false;}
  watchQuoteGeneration++;watch.clear();for(const k of list)watch.add(k);for(const k of watchQuotes.keys())if(!watch.has(k))watchQuotes.delete(k);void refreshWatchQuotes();return true;
 }
 function persistNames(list=[...watch]){
  return window.BPWorkspace.save('watch',{symbols:list,names:Object.fromEntries(list.filter(k=>names.has(k)).map(k=>[k,names.get(k)]))});
 }
 function addKey(k){
  if(!stock.test(k)&&!isCryptoKey(k))return;
  if(watch.has(k)){notice=window.BPDisplay.copy('已在观察清单中。');persistNames();}
  else if(persist([...watch,k])){notice=window.BPDisplay.copy('已加入：')+displayName(k);undo=null;}
  rerender();focusAction(adding?'finish-add':'save-watch');
 }
 function removeKey(k){
  const i=[...watch].indexOf(k);if(i<0)return;
  if(persist([...watch].filter(x=>x!==k))){undo={key:k,index:i};notice=window.BPDisplay.copy('已移除：')+displayName(k);}
  rerender();focusAction(undo?'undo-watch':'save-watch');
 }
 function undoRemove(){
  if(!undo)return;const {key,index}=undo;
  const list=[...watch];if(!list.includes(key))list.splice(Math.min(index,list.length),0,key);if(persist(list)){notice=window.BPDisplay.copy('已恢复：')+displayName(key);undo=null;}
  rerender();(body.querySelector('[data-symbol="'+key+'"][data-official="open-watch"]')||body.querySelector('[data-official="save-watch"]'))?.focus();
 }
 function noticeLine(){return '<div class="bp-list-status" role="status">'+(notice?esc(notice):'')+(undo?window.BPDisplay.copy(' <button type="button" class="bp-link" data-official="undo-watch">撤销移除</button>'):'')+'</div>';}
 function searchForm(value){return window.BPDisplay.copy('<form id="official-stock-form" class="bp-finder"><label class="bp-sr" for="official-symbol">股票名称或代码</label><input type="search" id="official-symbol" aria-describedby="official-stock-help" aria-controls="official-stock-results" autocomplete="off" maxlength="24" placeholder="输入股票名称或部分代码" value="')+esc(value)+window.BPDisplay.copy('"><button type="submit" class="outline">搜索</button><span id="official-stock-help" class="bp-sr">支持股票简称和部分代码匹配</span></form>');}
 // One same-origin batch snapshot read; browser never loops over upstream
 // quotes for the watch rows. DOM updates retain focus and scroll position.
 let watchQuotes=new Map(), watchQuoteBusy=false, watchQuoteOffline=false, watchRetention='session', watchPaused=false, watchQuoteGeneration=0;
 const watchStates={
  waiting:t('待获取','Waiting'),loading:t('读取中','Loading'),failed:t('更新失败','Refresh failed'),
  disabled:t('未启用来源','Source disabled'),paused:t('已暂停','Paused'),stale:t('旧快照','Stale'),
  closed:t('休市快照','Closed-session snapshot'),unverified:t('批次 / 时间待核','Batch / time unverified'),
  snapshot:t('有效快照','Snapshot'),unknown_calendar:t('日历未知','Calendar unknown')
 };
 const watchSource=s=>({'HiThink Financial-API':t('同花顺','HiThink'),'Galaxy AmazingData':t('银河','Galaxy'),
  'Tencent Quote':t('腾讯','Tencent'),'Sina Finance':t('新浪','Sina'),Eastmoney:t('东方财富','Eastmoney'),OKX_PUBLIC:'OKX'}[s]||'—');
 function watchQuoteCell(key,side=false){
  return '<span data-watch-quote-key="'+esc(key)+'" class="'+(side?'bp-terminal-watch-quote':'bp-watch-price-cell')+'"><b data-watch-price'+(side?' data-terminal-watch-price':'')+'>—</b><small data-watch-state'+(side?' data-terminal-watch-state':'')+'>'+watchStates.waiting+'</small>'+(!side?'<small data-watch-time></small>':'')+'</span>';
 }
 function paintWatchQuotes(){
  for(const node of body.querySelectorAll('[data-watch-quote-key]')){
   const key=node.dataset.watchQuoteKey, row=watchQuotes.get(key), q=row?.quote, v=q?marketValue(q.price,Number.MIN_VALUE):null;
   const state=watchQuoteOffline?t('本机连接中断','Local connection lost'):(watchStates[row?.state]||watchStates.waiting);
   const price=node.querySelector('[data-watch-price]'), caption=node.querySelector('[data-watch-state]'), timeNode=node.querySelector('[data-watch-time]');
   price.textContent=v===null?'—':quoteNumber(v,isCryptoKey(key)?2:3);
   caption.textContent=(q?q.currency+' · ':'')+state;
   const kind=q?.time_kind==='event'?t('行情时点','Source time'):q?.time_kind==='batch'?t('提供方批次','Provider batch'):t('仅读取时间','Receipt time only');
   const timestamp=q?.source_at||q?.received_at;
   const provenance=q?watchSource(q.source)+' · '+kind+' '+window.BPDisplay.time(timestamp):'';
   node.dataset.quoteState=watchQuoteOffline?'offline':row?.state||'waiting';
   node.title=q?provenance+' · '+t('读取于 ','Retrieved ')+window.BPDisplay.time(q.received_at)+' · '+state:state;
   if(timeNode)timeNode.textContent=provenance;
  }
  for(const el of body.querySelectorAll('[data-watch-retention]'))el.textContent=watchPaused?t('自动更新已暂停','Automatic refresh paused'):watchRetention==='approved'?
   t('行情自动更新 · 已授权在本机保留','Automatic refresh · approved local retention'):
   t('行情自动更新','Automatic market updates');
 }
 function applyCachedActiveQuote(){
  if(page()!=='market'||marketSection!=='instrument'||kind!=='stock'||loading||!watch.has(symbol))return;
  const row=watchQuotes.get(symbol),q=row?.quote,current=results.a_quote?.data;
  if(!q||!row||watchQuoteOffline)return;
  const old=['stale','closed','failed','paused','unknown_calendar'].includes(row.state);
  if(current&&Date.parse(q.received_at)<Date.parse(current.received_at))return;
  if(current&&current.source===q.source&&q.time_kind==='event'&&current.symbol_time&&Date.parse(q.source_at)<Date.parse(current.symbol_time))return;
  if(current&&q.received_at===current.received_at){
   if(old&&!stale(current)){results={...results,a_quote:{data:{...current,stale:true,fallback_source:'last_good_memory'}}};paint();}
   return;
  }
  results={...results,a_quote:{data:{source:q.source,synthetic:false,venue:symbol.endsWith('.SH')?'XSHG':'XSHE',market:'CN_A',kind:'quote',instrument_id:symbol,
   currency:q.currency,last_price:q.price,quote_state:'reported',received_at:q.received_at,provider_batch_at:q.time_kind==='batch'?q.source_at:null,
   symbol_time:q.time_kind==='event'?q.source_at:null,stale:old,...(old?{fallback_source:'last_good_memory'}:{}),freshness:q.time_kind==='event'?'source_timestamp_validated':'unverified'}}};
  paint();
 }
 async function refreshWatchQuotes(){
  if(watchQuoteBusy||document.hidden||!['market','watch'].includes(page()))return;
  watchQuoteBusy=true;const generation=watchQuoteGeneration;
  try{
   const res=await fetch('/api/v1/watch-quotes',{headers:{'X-BP-Local':'1'},cache:'no-store',mode:'same-origin',redirect:'error',signal:AbortSignal.timeout(5000)});
   if(!res.ok)throw Error();const data=await res.json();
   if(generation!==watchQuoteGeneration)return;
   if(data.version!==1||!Array.isArray(data.rows))throw Error();
   const next=new Map();
   for(const row of data.rows){
    if(!watch.has(row.symbol)||!Object.hasOwn(watchStates,row.state))continue;
    const q=row.quote;
    if(q!==null&&(q.symbol!==row.symbol||!marketValue(q.price,Number.MIN_VALUE)||!['USDT','CNY'].includes(q.currency)||
      !Number.isFinite(Date.parse(q.received_at))||!['event','batch','received_only'].includes(q.time_kind)))continue;
    next.set(row.symbol,row);
   }
   watchQuotes=next;watchQuoteOffline=false;watchRetention=data.retention==='approved'?'approved':'session';watchPaused=data.paused===true;
   paintWatchQuotes();applyCachedActiveQuote();
  }catch{if(generation===watchQuoteGeneration){watchQuoteOffline=true;paintWatchQuotes();}}
  finally{watchQuoteBusy=false;if(generation!==watchQuoteGeneration)void refreshWatchQuotes();}
 }
 setInterval(refreshWatchQuotes,5000);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)void refreshWatchQuotes();});
 function watchPage(){
  const keys=[...watch], n=keys.filter(isCryptoKey).length, filtered=keys.filter(x=>watchFilter==='all'||(watchFilter==='crypto')===isCryptoKey(x));
  const slice=window.BPPageSections.paginate(filtered,watchIndex,'watch');watchIndex=slice.index;
  const chips=[['all',window.BPDisplay.copy('全部'),keys.length],['stock',window.BPDisplay.copy('A 股'),keys.length-n],['crypto',window.BPDisplay.copy('加密货币'),n]].map(([f,t,c])=>'<button type="button" data-official="watch-filter" data-filter="'+f+'" aria-pressed="'+(watchFilter===f)+'">'+t+' <small>'+c+'</small></button>').join('');
  const adder=adding?window.BPDisplay.copy('<section class="bp-adder" aria-labelledby="bp-add-title"><div class="bp-section-head"><h2 id="bp-add-title">添加标的</h2><button type="button" class="bp-link" data-official="finish-add">完成</button></div><div class="bp-add-controls"><div class="toggle" aria-label="选择市场">')+['stock','crypto'].map((m,i)=>'<button type="button" data-official="add-market" data-market="'+m+'" aria-pressed="'+(addMarket===m)+'">'+[window.BPDisplay.copy('A 股'),window.BPDisplay.copy('加密货币')][i]+'</button>').join('')+'</div>'+(addMarket==='stock'?searchForm(watchQuery):window.BPDisplay.copy('<span class="bp-crypto-entry">比特币 <small>BTC/USDT · OKX 现货</small></span><button type="button" class="outline" data-official="add-btc" ')+(watch.has('BTC-USDT')?'disabled':'')+'>'+(watch.has('BTC-USDT')?window.BPDisplay.copy('已在清单'):window.BPDisplay.copy('加入清单'))+'</button>')+'</div><div id="official-stock-results"></div></section>':'';
  const row=k=>'<li class="bp-list-row"><button class="bp-identity" data-official="open-watch" data-symbol="'+esc(k)+'" type="button"><b>'+esc(displayName(k))+'</b><small>'+esc(isCryptoKey(k)?'BTC/USDT':k)+'</small></button><span class="bp-venue">'+venueLabel(k)+'</span>'+watchQuoteCell(k)+'<div class="bp-row-actions"><button type="button" class="bp-link" data-official="open-watch" data-symbol="'+esc(k)+window.BPDisplay.copy('" aria-label="查看 ')+esc(displayName(k))+window.BPDisplay.copy(' 档案">查看档案 <span aria-hidden="true">↗</span></button><button type="button" class="bp-icon" data-official="remove-watch" data-symbol="')+esc(k)+window.BPDisplay.copy('" aria-label="移除 ')+esc(displayName(k))+window.BPDisplay.copy('" title="移除自选"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 7h16M9 7V4h6v3M7 7l1 13h8l1-13M10 10v7m4-7v7"/></svg></button></div></li>');
  body.innerHTML=window.BPDisplay.copy('<div class="official-workspace bp-watchpage"><header class="bp-section-head"><div><span class="eyebrow">我的工作区</span><h1 id="official-title" tabindex="-1">观察清单</h1><p class="sub">')+t('集中管理关注的标的，自动更新最近报价。','Track your instruments and their latest available quotes.')+window.BPDisplay.copy('</p></div><button type="button" class="bp-primary" data-official="begin-add" aria-expanded="')+adding+window.BPDisplay.copy('">＋ 添加标的</button></header>')+adder+window.BPDisplay.copy('<section class="bp-list-box" aria-label="我的自选"><div class="bp-list-bar"><div class="bp-filters" aria-label="按市场筛选">')+chips+window.BPDisplay.copy('</div><span class="bp-local">本机自选 · ')+keys.length+window.BPDisplay.copy(' 个</span></div>')+(filtered.length?window.BPDisplay.copy('<div class="bp-list-caption" aria-hidden="true"><span>标的名称</span><span>交易市场</span>')+'<span>'+t('最近报价 / 状态','Last quote / status')+'</span>'+window.BPDisplay.copy('<span>操作</span></div><ul class="bp-list">')+slice.items.map(row).join('')+'</ul>'+slice.controls:'<div class="bp-empty"><b>'+(keys.length?window.BPDisplay.copy('该市场还没有自选'):window.BPDisplay.copy('从第一只关注的标的开始'))+window.BPDisplay.copy('</b><p>')+t('添加后可从这里打开标的档案，或在行情页打开自选抽屉。','Open an instrument here or use the watchlist drawer in Markets.')+window.BPDisplay.copy('</p></div>'))+'</section>'+noticeLine()+window.BPDisplay.copy('<p class="bp-footnote">')+'<span data-watch-retention></span> · '+t('报价缺失或过期均有标记；不代表逐笔实时。','Missing or stale quotes are labeled; not a live tick feed.')+window.BPDisplay.copy('</p></div>');
  if(adding&&addMarket==='stock')paintStockSearch();
  paintWatchQuotes();void refreshWatchQuotes();
 }
 function profileHead(){
  const k=currentKey(),valid=isCryptoKey(k)||stock.test(k);
  return window.BPDisplay.copy('<header class="bp-profile-head"><div><div class="eyebrow">标的档案</div><h1 id="official-title" tabindex="-1">')+esc(valid?displayName(k):window.BPDisplay.copy('选择研究标的'))+'</h1>'+(valid?'<p class="bp-identity-line">'+(isCryptoKey(k)?'<strong>BTC/USDT</strong> · ':'')+venueLabel(k)+'</p>':window.BPDisplay.copy('<p class="sub">搜索一只股票，或切换到加密货币查看 BTC 现货。</p>'))+'</div>'+(valid?'<button type="button" class="outline" data-official="save-watch" aria-pressed="'+watch.has(k)+'">'+(watch.has(k)?window.BPDisplay.copy('✓ 已加自选'):window.BPDisplay.copy('＋ 加入自选'))+'</button>':'')+'</header>'+noticeLine();
 }
 let marketSection='overview', profileSection='quote', automaticStock='';
 let terminalWatchPage=0,terminalWatchExpanded=null;
 function profileSections(){
  const quote='<div id="official-output" class="official-output"></div>';
  if(!currentKey())return quote;
  const sections=[['quote',t('报价与走势','Price & chart'),quote]];
  if(kind==='crypto')sections.push(['derivatives',t('衍生品','Derivatives'),derivativeTools()]);
  else sections.push(['reports',t('财报与事件','Financials & events'),corporateTools()],
   ['filings',t('公告原文','Filings'),filingTools()],['history',t('历史补充','Additional history'),baoTools()]);
  return window.BPPageSections.render('profile',t('标的档案分类','Instrument profile sections'),sections,profileSection);
 }

 let nextStockStart=0,suspended=false,restoreReport=false;
 let kind='stock',symbol='',input='',request=null,round=0,results={},loading=false,report=false,validation='';
 let corporateRequest=null, corpRound=0, corpResults={}, corpStarted=false, corpMode='annual', baoRequest=null, baoResult=null;
 const activeCorp=()=>corpMode==='quarterly'?quarterly:corpMode==='events'?events:annual;
 let derivativesResult=null, derivativeState='waiting';
 let stockSearchRequest=null, stockSearchResult=null;
 function stopStockSearch(){
  stockSearchRequest?.abort();stockSearchRequest=null;stockSearchResult=null;
 }
 function paintStockSearch(){
  const output=body.querySelector('#official-stock-results');
  const form=body.querySelector('#official-stock-form');
  if(!output||!form)return;
  output.setAttribute('aria-busy',String(!!stockSearchRequest));
  if(stockSearchRequest){output.innerHTML=window.BPDisplay.copy('<p role="status" class="sub">正在搜索 A 股…</p>');return;}
  if(!stockSearchResult){output.innerHTML='';return;}
  if(stockSearchResult.error){output.innerHTML='<p role="status" class="official-warn">'+esc(stockSearchResult.error)+'</p>';return;}
  const {items,more}=stockSearchResult;const picking=page()==='watch';
  if(!items.length){output.innerHTML=window.BPDisplay.copy('<p role="status" class="sub">没有匹配的沪深 A 股，试试更完整的代码或简称。</p>');return;}
  output.innerHTML=window.BPDisplay.copy('<p role="status" class="sub">找到 ')+items.length+window.BPDisplay.copy(' 个候选')+(more?window.BPDisplay.copy('（可缩小搜索范围）'):'')+window.BPDisplay.copy('，请选择一只。</p>')+
   window.BPDisplay.copy('<ul class="corporate-notices" aria-label="A 股搜索结果">')+items.map(r=>'<li><button type="button" class="outline" data-official="choose-stock" data-symbol="'+esc(r.symbol)+'">'+esc(r.name)+' <small>'+venueLabel(r.symbol)+'</small>'+(picking?'<span class="bp-match-action">'+(watch.has(r.symbol)?window.BPDisplay.copy('已在清单'):window.BPDisplay.copy('＋ 加入'))+'</span>':'')+'</button></li>').join('')+'</ul>';
 }
 async function searchStock(term){
  stopStockSearch();
  const request=new AbortController();
  stockSearchRequest=request;paintStockSearch();
  let result;
  try{
   const response=await fetch('/api/v1/ticker-search',{method:'POST',credentials:'same-origin',mode:'same-origin',
    cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:term}),signal:request.signal});
   if(!response.ok){
    result={error:({429:window.BPDisplay.copy('搜索请求过于频繁，请稍后再试。'),503:window.BPDisplay.copy('同花顺尚未配置或暂不可用。'),403:window.BPDisplay.copy('同花顺未授权标的搜索。'),422:window.BPDisplay.copy('请输入股票代码或名称。')})[response.status]||window.BPDisplay.copy('股票搜索暂时不可用，请稍后再试。')};
   }else{
    const v=await response.json();
    if(v?.source!=='HiThink Financial-API'||v.market!=='CN_A'||v.synthetic!==false||!Array.isArray(v.items))throw Error();
    const items=v.items.slice(0,12).filter(r=>typeof r?.symbol==='string'&&stock.test(r.symbol)&&validName(r.name));
    result={items,more:v.possibly_more===true};
   }
  }catch{result={error:window.BPDisplay.copy('股票搜索暂时不可用，请稍后再试。')};}
  if(request.signal.aborted||request!==stockSearchRequest||(page()==='watch'?(!adding||addMarket!=='stock'||watchQuery.normalize('NFKC').trim()!==term):(kind!=='stock'||input.normalize('NFKC').trim()!==term)))return;
  stockSearchRequest=null;stockSearchResult=result;paintStockSearch();
 }
 function openStock(symbolCode){
  stopStockSearch();select(symbolCode);rerender();if(page()!=='market')load();body.querySelector(page()==='chat'?'#bp-research-question':page()==='market'?'#market-instrument':'#official-title')?.focus();
 }
 let filingRequest=null,filingResult=null,filingDate='';
 const dayPattern=/^\d{4}-\d{2}-\d{2}$/;
 function lastClosedDate(){return new Date(Date.now()+8*3600000-86400000).toISOString().slice(0,10);}
 function resetFiling(){filingRequest?.abort();filingRequest=null;filingResult=null;filingDate='';}
 const derivativePage=()=>kind==='crypto'&&page()==='profile';
 const derivativeVisible=()=>derivativePage()&&profileSection==='derivatives'&&!document.hidden&&!!body.querySelector('#profile-panel-derivatives:not([hidden]) #btc-swap-output');
 const derivativeCache=window.MakeDerivativeCache({visible:derivativeVisible,update:entry=>{derivativeState=entry.state;derivativesResult=entry.data?{data:entry.data}:null;paintDerivatives();}});
 const corpPage=()=>page()==='chat'||page()==='profile';
 const baoPage=()=>page()==='profile'||page()==='market';
 const baoEnabled=()=>kind==='stock'&&stock.test(symbol)&&baoPage();
 function stopBao(clear=false){baoRequest?.abort();baoRequest=null;if(clear)baoResult=null;}
 const corpEnabled=()=>kind==='stock'&&stock.test(symbol)&&corpPage();
 function stopCorporate(clear=false){
  corpRound++;corporateRequest?.abort();corporateRequest=null;
  if(clear){corpResults={};corpStarted=false;corpMode='annual';}
 }
 const stop=()=>{stopMinutePoll();autoQuote?.abort();autoQuote=null;derivativeCache.pause();derivativesResult=null;derivativeState='waiting';round++;request?.abort();request=null;loading=false;results={};report=false;};
 const name=()=>kind==='crypto'?window.BPDisplay.copy('OKX · BTC/USDT 现货'):(symbol?displayName(symbol):window.BPDisplay.copy('A 股'));
 const currency=()=>kind==='crypto'?'USDT':'CNY';
 const usable=x=>x!==''&&x!==null&&x!==undefined&&Number.isFinite(Number(x))&&Number(x)>0;
 let btcPeriod='1H';
 const cryptoSeries=()=>btcPeriod==='1m'?'btc_spot_1m':'btc_spot';
 const isCryptoAction=action=>['btc_spot','btc_spot_1m','btc_ticker'].includes(action);
 function scope(action,v,target){
  if(v?.synthetic!==false)return false;
  if(action==='btc_ticker')return v.source==='OKX_PUBLIC'&&v.venue==='OKX'&&v.product==='SPOT'&&v.instrument==='BTC-USDT'&&v.currency==='USDT'&&v.kind==='ticker'&&usable(v.last_price)&&Number.isFinite(Date.parse(v.ticker_generated_at))&&Number.isFinite(Date.parse(v.retrieved_at))&&['fresh','stale'].includes(v.freshness);
  if(action==='btc_spot'||action==='btc_spot_1m')return v.source==='OKX_PUBLIC'&&v.venue==='OKX'&&v.product==='SPOT'&&v.instrument==='BTC-USDT'&&v.currency==='USDT'&&v.interval===(action==='btc_spot_1m'?'1m':'1H')&&Array.isArray(v.bars);
  if(action==='a_baostock_daily')return v.source==='BaoStock'&&v.instrument_id===target&&v.market==='CN_A'&&
   v.venue===(target.endsWith('.SH')?'XSHG':'XSHE')&&v.currency==='CNY'&&v.kind==='daily'&&v.interval==='1d'&&v.adjust==='none'&&Array.isArray(v.items);
  const publicSources=new Set(['Tencent Quote','Sina Finance','Eastmoney']);
  const standby=v.fallback_source==='provider_failover'&&['HITHINK_UNAVAILABLE','HITHINK_RATE_LIMIT','HITHINK_NOT_CONFIGURED'].includes(v.fallback_reason);
  const galaxy=standby&&action==='a_quote'&&v.source==='Galaxy AmazingData'&&v.quote_state==='reported'&&
   v.freshness==='source_timestamp_validated'&&typeof v.symbol_time==='string'&&usable(v.last_price);
  const bao=standby&&action==='a_daily'&&v.source==='BaoStock';
  const pub=standby&&publicSources.has(v.source)&&(action==='a_quote'||action==='a_daily'||(v.source==='Eastmoney'&&(Object.hasOwn(corporate,action)||action==='a_dragon_tiger')));
  if((v.source!=='HiThink Financial-API'&&!galaxy&&!bao&&!pub)||v.instrument_id!==target||v.market!=='CN_A'||v.venue!==(target.endsWith('.SH')?'XSHG':'XSHE'))return false;
  if(action==='a_dragon_tiger')return v.kind==='dragon_tiger'&&v.board_type==='all'&&v.amount_unit==='CNY'&&Array.isArray(v.items);
  if(action==='a_stock_news')return v.kind==='stock_news'&&Array.isArray(v.items);
  if(Object.hasOwn(corporate,action))return Array.isArray(v.items)&&v.kind===corpKinds[action]&&(action==='a_notices'||v.currency==='CNY'&&v.period===(Object.hasOwn(quarterly,action)?'quarterly':'annual')&&v.scope==='consolidated'&&v.historical_as_of_verified===false);
  return v.currency==='CNY'&&(action==='a_quote'?v.kind==='quote'&&['reported','no_quote'].includes(v.quote_state):v.kind==='daily'&&v.interval==='1d'&&v.adjust==='none'&&Array.isArray(v.items));
 }
 async function one(action,target,signal){
  try{
   if(!isCryptoAction(action)){
    const delay=Math.max(0,nextStockStart-Date.now());
    if(delay)await new Promise(resolve=>{
     const done=()=>{clearTimeout(timer);signal.removeEventListener('abort',done);resolve();};
     const timer=setTimeout(done,delay);signal.addEventListener('abort',done,{once:true});
    });
    if(signal.aborted)return {error:window.BPDisplay.copy('请求已取消')};
    nextStockStart=Date.now()+1250;
   }
   const response=await fetch('/api/v1/live/query',{method:'POST',credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify(isCryptoAction(action)?{action}:{action,symbol:target}),signal});
   if(!response.ok){
    const status=response.status;
    if(status===429)return {error:window.BPDisplay.copy('请求受限，稍后再试'),limited:true};
    if(status===403)return {error:window.BPDisplay.copy('当前数据源未授权此项或拒绝请求')};
    if(action==='a_baostock_daily')return {error:window.BPDisplay.copy('尚无该标的可读取的 BaoStock 本机日线，或资料未通过校验')};
    if(status===404)return {error:window.BPDisplay.copy('数据源未提供此项资料')};
    return {error:window.BPDisplay.copy('数据源暂不可用')};
   }
   const data=await response.json();
   return scope(action,data,target)?{data}:{error:window.BPDisplay.copy('返回的标的或口径不符，未展示')};
  }catch(e){return {error:window.BPDisplay.copy('暂时无法读取行情')};}
 }
 async function load(){
  stop();
  if(!pages[page()]||['watch','chat'].includes(page())||kind==='stock'&&!stock.test(symbol))return;
  const token=round, target=symbol, actions=kind==='crypto'?['btc_ticker',cryptoSeries()]:['a_quote','a_daily'];
  request=new AbortController(); const {signal}=request;loading=true;paint();
  for(const a of actions){
   if(signal.aborted)return;
   const result=await one(a,target,signal);
   if(token!==round||signal.aborted||!pages[page()])return;
   results={...results,[a]:result};paint();
  }
  loading=false;request=null;paint();queueLabels();
 }
 async function loadCorporate(mode='annual'){
  if(!corpEnabled()||loading||corporateRequest||baoRequest)return;
  stopCorporate(true);corpStarted=true;corpMode=mode;
  const token=corpRound,target=symbol, actions=Object.keys(activeCorp());
  corporateRequest=new AbortController();
  const {signal}=corporateRequest;
  paintCorporate();paintBao();
  for(let i=0;i<actions.length;i++){
   if(signal.aborted)return;
   const action=actions[i], result=await one(action,target,signal);
   if(token!==corpRound||signal.aborted||symbol!==target||!corpEnabled())return;
   corpResults[action]=result;
   if(result.limited){
    for(const skipped of actions.slice(i+1))corpResults[skipped]={error:window.BPDisplay.copy('因限流暂停，未发出请求')};
    break;
   }
   paintCorporate();
  }
  corporateRequest=null;paintCorporate();paintBao();
 }
 async function loadBao(){
  if(!baoEnabled()||loading||corporateRequest||baoRequest)return;
  stopBao(true);
  const target=symbol,controller=new AbortController();
  baoRequest=controller;paintBao();paintCorporate();
  const result=await one('a_baostock_daily',target,controller.signal);
  if(controller.signal.aborted||symbol!==target||!baoEnabled()||baoRequest!==controller)return;
  baoRequest=null;baoResult=result;paintBao();paintCorporate();
 }
 function paintBao(){
  const refresh=body.querySelector('[data-official="refresh"]');
  if(refresh)refresh.setAttribute('aria-disabled',String(!!corporateRequest||!!baoRequest));
  const out=body.querySelector('#baostock-output');
  if(!out)return;
  const btn=body.querySelector('[data-official="baostock"]');
  btn.setAttribute('aria-disabled',String(loading||!!corporateRequest||!!baoRequest));
  btn.textContent=baoRequest?window.BPDisplay.copy('正在读取…'):baoResult?window.BPDisplay.copy('重新读取 BaoStock 日线'):window.BPDisplay.copy('读取 BaoStock 日线');
  out.setAttribute('aria-busy',String(!!baoRequest));
  if(baoRequest){out.innerHTML=window.BPDisplay.copy('<p class="sub" role="status">正在核对本机日线文件…</p>');return;}
  if(!baoResult){out.innerHTML='';return;}
  if(baoResult.error){out.innerHTML='<p class="official-warn" role="status">'+esc(baoResult.error)+'。</p>';return;}
  const v=baoResult.data;
  out.innerHTML=series(v,rows(v),false);
 }
 function baoTools(){
  if(!baoEnabled())return '';
  return window.BPDisplay.copy('<section class="pro-card corporate-card" aria-labelledby="official-bao-title"><header><div><h2 id="official-bao-title">历史日线补充 · BaoStock</h2><p class="sub">独立展示导入的本机不复权日线，不与同花顺拼接，不作为当前报价。</p></div><button type="button" class="outline" data-official="baostock" aria-controls="baostock-output">读取 BaoStock 日线</button></header><div id="baostock-output"></div></section>');
 }
 const dateLabel=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)?v:window.BPDisplay.copy('未提供');
 function money(v){
  if(typeof v!=='string'||!/^\-?\d{1,26}(\.\d{1,18})?$/.test(v))return '—';
  const [integer,fraction]=v.split('.');
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(fraction===undefined?'':'.'+fraction);
 }
 function statements(v){
  const entries=v.items.filter(r=>r&&dateLabel(r.period_end)!==window.BPDisplay.copy('未提供')).slice(0,12);
  const fields=Object.keys(labels).filter(key=>entries.some(r=>Object.hasOwn(r,key)));
  if(!entries.length||!fields.length)return window.BPDisplay.copy('<p class="sub">暂无可展示的财务数据。</p>');
  return '<div class="official-table corporate-table" tabindex="0" role="region" aria-label="'+esc(activeCorp()[Object.keys(activeCorp()).find(k=>corpKinds[k]===v.kind)]||window.BPDisplay.copy('财报'))+window.BPDisplay.copy('，可横向滚动"><table><thead><tr><th scope="col">报告期末</th><th scope="col">披露日期</th>')+fields.map(f=>'<th scope="col">'+esc(labels[f])+'</th>').join('')+'</tr></thead><tbody>'+entries.map(r=>'<tr><th scope="row">'+esc(dateLabel(r.period_end))+'</th><td>'+esc(dateLabel(r.disclosed_date))+'</td>'+fields.map(f=>'<td>'+esc(money(r[f]))+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
 }
 function officialLink(s){
  if(typeof s!=='string'||s.length>400||!/^https:\/\/news\.10jqka\.com\.cn\/field\/sn\/\d{8}\/[0-9]{1,32}\.shtml$/.test(s))return null;
  return s;
 }
 function notices(v){
  const entries=v.items.filter(r=>typeof r?.title==='string'&&r.title.trim()).slice(0,12);
  if(!entries.length)return window.BPDisplay.copy('<p class="sub">暂无可展示的公告。</p>');
  return '<ul class="corporate-notices">'+entries.map(r=>{
   const href=officialLink(r.url), date=dateLabel(r.published_on);
   return '<li><span><b>'+esc(r.title)+'</b><small>'+esc(date)+(r.notice_type?' · '+esc(r.notice_type):'')+'</small></span>'+(href?'<a class="outline" href="'+esc(href)+window.BPDisplay.copy('" target="_blank" rel="noopener noreferrer">查看同花顺公告页</a>'):window.BPDisplay.copy('<small>暂无可核验链接</small>'))+'</li>';
  }).join('')+'</ul>';
 }
 function evidenceEvent(action,v){
  if(action==='a_dragon_tiger'){
   const listing=v.items.slice(0,12).map(r=>'<li><span><b>'+esc(typeof r?.range_days==='number'?r.range_days+t(' 日统计','-day total'):window.BPDisplay.copy('统计区间未提供'))+t('</b><small>买入 ','</b><small>Bought ')+esc(money(r?.buy_value))+t(' · 卖出 ',' · Sold ')+esc(money(r?.sell_value))+t(' · 净额 ',' · Net ')+esc(money(r?.net_value))+t(' 元</small>',' CNY</small>')+(typeof r?.listing_reason==='string'?t('<small>上榜条件：','<small>Listing criteria: ')+esc(r.listing_reason)+'</small>':'')+'</span></li>').join('');
   return '<p class="sub">'+esc(v.source)+t(' 最新可用榜单 ',' · Latest available list ')+esc(dateLabel(v.trade_date))+t(' · 仅披露满足上榜条件的交易；不代表完整资金流，也不推断盘中实时上榜。</p>',' · Only qualifying trades appear. This list cannot show all flows or confirm an intraday listing.</p>')+
    (listing?'<ul class="corporate-notices">'+listing+'</ul>':t('<p class="sub">该标的未出现在本次返回榜单中，不表示没有机构交易。</p>','<p class="sub">This instrument is absent from the current list. Institutional trades may still have occurred.</p>'));
  }
  const items=v.items.filter(r=>typeof r?.title==='string'&&r.title.trim()).slice(0,12);
  if(!items.length)return t('<p class="sub">本次未返回该标的新闻，不代表没有新披露。</p>','<p class="sub">No news was returned. Check company filings for any new disclosures.</p>');
  return t('<p class="sub">媒体报道线索，不等于公司正式披露，不据此断定股价变动原因。</p><ul class="corporate-notices">','<p class="sub">Media reports do not replace company filings or establish the cause of price movements.</p><ul class="corporate-notices">')+items.map(r=>{
   const url=typeof r.url==='string'&&/^https:\/\/news\.10jqka\.com\.cn\/\d{8}\/c[0-9]{1,24}\.shtml$/.test(r.url)?r.url:null;
   return '<li><span><b>'+esc(r.title)+'</b><small>'+esc(r.publisher||t('发布方未提供','Publisher unavailable'))+' · '+esc(r.published_at?stamp(r.published_at):dateLabel(r.published_on))+'</small></span>'+
    (url?'<a class="outline" href="'+esc(url)+t('" target="_blank" rel="noopener noreferrer">查看来源</a>','" target="_blank" rel="noopener noreferrer">View source</a>'):'')+'</li>';
  }).join('')+'</ul>'+(v.has_more?t('<p class="sub">仅显示首批新闻。</p>','<p class="sub">Only the first page of news is shown.</p>'):'');
 }
 function corporateFacts(){
  if(page()!=='chat'||corporateRequest||corpMode==='events')return '';
  const groups=[
   ['a_income',['operating_income','parent_holder_net_profit']],
   ['a_cash',['act_cash_flow_net']],
   ['a_balance',['assets_total','total_debt']]
  ].map(([action,fields])=>[corpMode==='quarterly'?action+'_quarterly':action,fields]);
  const periods=groups.flatMap(([k])=>(corpResults[k]?.data?.items??[]).map(r=>dateLabel(r?.period_end))).filter(x=>x!==window.BPDisplay.copy('未提供'));
  const anchor=periods.sort().at(-1);
  if(!anchor)return '';
  const facts=groups.flatMap(([action,fields])=>{
   const row=corpResults[action]?.data?.items?.find(x=>x?.period_end===anchor);
   if(!row)return [];
   return fields.flatMap(key=>{
    const value=money(row[key]);
    return value==='—'?[]:[{key,value,source:corpResults[action].data.source,disclosed:dateLabel(row.disclosed_date)}];
   });
  });
  if(!facts.length)return '';
  return window.BPDisplay.copy('<section class="corporate-group corporate-facts"><h3>本期财务事实</h3><p class="sub">报告期末 ')+esc(anchor)+' · '+(corpMode==='quarterly'?window.BPDisplay.copy('季度'):window.BPDisplay.copy('年度'))+t('合并报表 · 人民币元。仅摘录同一报告期的字段，各表披露日可不同。</p><dl>',' consolidated statements · CNY. Figures cover the same reporting period but may have different filing dates.</p><dl>')+
    facts.map(f=>'<div><dt>'+esc(labels[f.key])+'</dt><dd><strong>'+esc(f.value)+window.BPDisplay.copy('</strong><small>披露日期 ')+esc(f.disclosed)+' · '+esc(f.source)+'</small></dd></div>').join('')+'</dl></section>';
 }
 function paintCorporate(){
  const section=body.querySelector('#corporate-output');
  if(!section)return;
  for(const [key,mode,title] of [['corporate','annual',window.BPDisplay.copy('年度财报与公告')],['corporate-quarter','quarterly',window.BPDisplay.copy('季度财报')],['corporate-events','events',window.BPDisplay.copy('交易异动与资讯')]]){
   const btn=body.querySelector('[data-official="'+key+'"]');
   if(btn){btn.disabled=loading||!!corporateRequest||!!baoRequest;btn.setAttribute('aria-pressed',String(corpStarted&&corpMode===mode));btn.textContent=corporateRequest&&corpMode===mode?window.BPDisplay.copy('正在读取…'):title;}
  }
  section.setAttribute('aria-busy',String(!!corporateRequest));
  if(!corpStarted){section.innerHTML='';return;}
  const entries=Object.entries(activeCorp());
  section.innerHTML='<p class="sub" role="status">'+(corporateRequest?t('逐项读取 · ','Loading · ')+Object.keys(corpResults).length+' / '+entries.length:t('本轮读取结束','Lookup complete'))+'</p>'+corporateFacts()+
   entries.map(([k,title])=>{
    const result=corpResults[k];
    if(!result)return '';
    const v=result.data, notice=k==='a_notices', event=Object.hasOwn(events,k);
    return '<section class="corporate-group"><h3>'+esc(title)+'</h3>'+(v?label(v)+(notice?notices(v):event?evidenceEvent(k,v):'<p class="sub">'+(v.period==='quarterly'?t('季度合并报表 · 资产负债表为期末数；利润和现金流保留来源口径，单季/累计未逐项核验，不计算同比','Quarterly consolidated statements · Balance sheet figures are period-end values. Income and cash flow are as reported. Quarterly and year-to-date figures may differ in scope, so year-over-year changes are omitted.'):t('年度合并报表','Annual consolidated statements'))+t(' · 金额单位：人民币元（每股项另注） · — 表示缺失</p>',' · Figures in CNY. Per-share items are labeled. A dash indicates missing data.</p>')+statements(v)):'<p class="official-warn">'+esc(result.error)+'。</p>')+'</section>';
   }).join('');
 }
 function filingTools(){
  if(!corpEnabled())return '';
  const last=lastClosedDate();
  return window.BPDisplay.copy('<section class="pro-card corporate-card" aria-labelledby="filing-title"><header><div><h2 id="filing-title">公告原文与更正</h2><p class="sub">按北京时间完整自然日查阅；只显示已核对的披露，不提供全市场覆盖。</p></div></header><form id="filing-version-form" class="official-controls"><label for="filing-cutoff">查截至哪一天</label><input id="filing-cutoff" type="date" max="')+esc(last)+'" min="1990-01-01" required value="'+esc(filingDate||last)+window.BPDisplay.copy('"><button type="submit" class="outline">查看披露版本</button></form><div id="filing-version-output" aria-live="polite"></div></section>');
 }
 function safeFiling(userLink){
  return typeof userLink==='string'&&/^https:\/\/static\.cninfo\.com\.cn\/finalpage\/\d{4}-\d{2}-\d{2}\/\d{1,16}\.PDF(?:#page=[1-9]\d{0,3})?$/.test(userLink)?userLink:null;
 }
 function paintFiling(){
  const node=body.querySelector('#filing-version-output');
  if(!node)return;
  node.setAttribute('aria-busy',String(!!filingRequest));
  if(filingRequest){node.textContent=window.BPDisplay.copy('正在核对截止日…');return;}
  if(!filingResult){node.textContent='';return;}
  const state=filingResult.state,r=filingResult.record;
  if(state==='not_covered'){node.textContent=window.BPDisplay.copy('该标的暂未接入版本核对。');return;}
  if(state==='not_yet_disclosed'){node.textContent=t('截至 ','As of ')+filingResult.cutoff_date+t('，所核对的这份年报尚未披露。',', this annual report had not yet been published.');return;}
  const original=safeFiling(r?.source_url), corrected=safeFiling(r?.correction_url);
  if(state!=='available'||!original){node.textContent=window.BPDisplay.copy('未能读取可校验的披露记录。');return;}
  const external=(url,label)=>'<a class="outline" href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+label+'</a>';
  node.innerHTML='<div class="corporate-group"><h3>'+esc(r.edition)+window.BPDisplay.copy('</h3><p class="sub">报告期末 ')+esc(r.report_period_end)+t(' · 版本披露日 ',' · Version published ')+esc(r.published_on)+t(' · 巨潮资讯</p><div class="official-controls">',' · CNINFO</p><div class="official-controls">')+external(original,window.BPDisplay.copy('查看年报原文'))+(corrected?external(corrected,window.BPDisplay.copy('查看更正公告')):'')+'</div></div>';
 }
 async function loadFiling(day){
  if(!corpEnabled()||!dayPattern.test(day)||day>lastClosedDate())return;
  filingRequest?.abort();filingDate=day;
  const ctl=new AbortController(), target=symbol;filingRequest=ctl;filingResult=null;paintFiling();
  let outcome={state:'invalid'};
  try{
   const params=new URLSearchParams({symbol:target,as_of:day});
   const r=await fetch('/api/v1/filing-version?'+params,{credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',signal:ctl.signal});
   if(r.ok){
    const v=await r.json();
    if(v?.synthetic===false&&v.source==='CNINFO'&&v.kind==='filing_version'&&v.instrument_id===target&&v.cutoff_date===day)outcome=v;
   }
  }catch{}
  if(ctl.signal.aborted||ctl!==filingRequest||symbol!==target||!corpEnabled())return;
  filingRequest=null;filingResult=outcome;paintFiling();
 }
 function corporateTools(){
  if(!corpEnabled())return '';
  return window.BPDisplay.copy('<section class="pro-card corporate-card" aria-labelledby="official-corporate-title"><header><div><h2 id="official-corporate-title">公司财报与事件</h2><p class="sub">按同一标的查询；财报期末、披露日期和取数时间分别显示。不能替代历史时点证据。</p></div><div class="official-controls" aria-label="财报范围"><button type="button" class="outline" data-official="corporate" aria-controls="corporate-output" aria-pressed="false">年度财报与公告</button><button type="button" class="outline" data-official="corporate-quarter" aria-controls="corporate-output" aria-pressed="false">季度财报</button><button type="button" class="outline" data-official="corporate-events" aria-controls="corporate-output" aria-pressed="false">交易异动与资讯</button></div></header><div id="corporate-output"></div></section>');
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
   seen.set(t,{t,c:r.close,o:r.open,h:r.high,l:r.low,q:isCrypto?r.volume_btc:r.volume,a:isCrypto?r.turnover_usdt:r.turnover});
  }
  return [...seen.values()].sort((a,b)=>Date.parse(a.t)-Date.parse(b.t)).slice(v.interval==='1m'?-120:-30);
 }
 function calendarData(v){
  const c=v?.calendar_coverage;
  if(!c||typeof c!=='object'||c.scope!=='scheduled_exchange_sessions_only'||c.venue!==v.venue)return null;
  const iso=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
  const dates=arr=>Array.isArray(arr)?[...new Set(arr.filter(iso))].sort():[];
  const sources=Array.isArray(c.source_urls)?[...new Set(c.source_urls.filter(s=>typeof s==='string'&&(
   /^https:\/\/www\.sse\.com\.cn\/disclosure\/announcement\/general\/c\/c_\d{8}_\d{8}\.shtml$/.test(s)||
   /^https:\/\/(?:www|investor)\.szse\.cn\/disclosure\/notice\/general\/t\d{8}_\d{6}\.html$/.test(s)||
   s==="https://stcn.com/xinpi/jg-detail.html?id=10140063"
  )))].slice(0,8):[];
  const closed=Number.isSafeInteger(c.known_closure_between)&&c.known_closure_between>=0?c.known_closure_between:null;
  return {complete:c.coverage_complete===true&&sources.length>0,closed,missing:dates(c.candidate_missing_dates),unexpected:dates(c.unexpected_dates),sources};
 }
 function calendarLine(c){
  if(!c)return '';
  const shortened=xs=>xs.slice(0,6).join(t('、',', '))+(xs.length>6?t(' 等 ',' and others · ')+xs.length+t(' 日',' days'):'');
  const links=c.sources.map(url=>'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+(url==='https://stcn.com/xinpi/jg-detail.html?id=10140063'?t('深交所（披露平台刊载）','SZSE (disclosure platform)'):url.includes('sse.com.cn')?window.BPDisplay.copy('上交所'):window.BPDisplay.copy('深交所'))+'</a>').join(' · ');
  return window.BPDisplay.copy('<div class="official-calendar"><p class="sub"><b>交易日历核对</b> · ')+(c.complete?window.BPDisplay.copy('已覆盖该段日期'):window.BPDisplay.copy('部分日期未核实'))+
   (c.closed!==null?t(' · 已识别 ',' · ')+c.closed+t(' 个计划休市或周末日期',' scheduled closures or weekend days'):'')+'</p>'+
   (c.missing.length?t('<p class="official-warn">候选缺口：','<p class="official-warn">Possible gaps: ')+esc(shortened(c.missing))+t('。可能是个股停牌或数据未返回，不画跨缺口连线。</p>','. Trading may have been suspended or data may be missing. The chart leaves gaps open.</p>'):'')+
   (c.unexpected.length?t('<p class="official-warn">计划休市日出现数据：','<p class="official-warn">Data on scheduled market holidays: ')+esc(shortened(c.unexpected))+t('。请核对提供方口径。</p>','. Check the source methodology.</p>'):'')+
   t('<p class="sub">仅核对首尾记录之间的计划，不代表个股实际开盘或完整性。','<p class="sub">The calendar covers scheduled sessions between the first and last records. Actual trading and data completeness are unverified.')+(links?window.BPDisplay.copy(' 公告：')+links:'')+'</p></div>';
 }
 function stale(v){return v?.stale===true||v?.freshness==='stale';}
 function label(v){
  const galaxy=v.source==='Galaxy AmazingData';
  const pubNames={'Tencent Quote':'腾讯行情','Sina Finance':'新浪财经','Eastmoney':'东方财富'};
  const pub=Object.hasOwn(pubNames,v.source);
  const sourceText=v.product==='SPOT'?window.BPDisplay.copy('OKX 官方公开行情'):v.source==='BaoStock'?'BaoStock':galaxy?window.BPDisplay.copy('银河 · AmazingData'):pub?window.BPDisplay.copy(pubNames[v.source]):window.BPDisplay.copy('同花顺 Financial-API');
  const reasonText=v.fallback_reason==='HITHINK_RATE_LIMIT'?window.BPDisplay.copy('主源限流'):v.fallback_reason==='HITHINK_NOT_CONFIGURED'?window.BPDisplay.copy('主源未配置'):window.BPDisplay.copy('主源暂不可用');
  const targetText=galaxy?t('银河同标的盘中快照','Galaxy intraday snapshot for this instrument'):pub?window.BPDisplay.copy(pubNames[v.source])+window.BPDisplay.tr('（公开备源）',' (public backup)'):t(' BaoStock 同标的不复权历史日线','BaoStock unadjusted daily bars for this instrument');
  return window.BPDisplay.copy('<p class="sub">来源：')+sourceText+(v.source==='BaoStock'?window.BPDisplay.copy(' · 本机文件取数时间 '):window.BPDisplay.copy(' · 获取于 '))+esc(stamp(v.received_at??v.retrieved_at))+(galaxy||pub&&v.symbol_time?window.BPDisplay.copy(' · 行情时间 ')+esc(stamp(v.symbol_time)):v.provider_batch_at?window.BPDisplay.copy(' · 提供商批次 ')+esc(stamp(v.provider_batch_at)):'')+'</p>'+
   (v.fallback_source==='provider_failover'?'<p class="official-warn" role="status">'+reasonText+t('，已切到','. Now showing ')+targetText+t('。','.')+'</p>':'')+
   (stale(v)?'<p class="official-warn">'+(v.fallback_source==='last_good_memory'?window.BPDisplay.copy('上次取得的行情，非实时'):window.BPDisplay.copy('最近闭合 K 线已偏旧，非实时'))+'</p>':'');
 }
 function cryptoPeriodControl(){
  return '<div class="toggle bp-crypto-timeframe" role="group" aria-label="'+t('K 线周期','Chart interval')+'">'+
   [['1H',t('1 小时','1 hour')],['1m',t('1 分钟','1 minute')]].map(([id,label])=>
    '<button type="button" data-official="btc-period" data-period="'+id+'" aria-pressed="'+(btcPeriod===id)+'">'+label+'</button>').join('')+'</div>';
 }
 function series(v,rs,btc){
  const period=btc?cryptoPeriodControl():'';
  if(!v)return period?'<section class="pro-card bp-trend"><h2>'+t('现货走势','Spot chart')+'</h2>'+period+'</section>':'';
  const headings=btc?(v.interval==='1m'?t('已闭合 1 分钟现货 K 线（USDT）','Closed 1-minute spot candles (USDT)'):
   window.BPDisplay.copy('已闭合 1 小时现货 K 线（USDT）')):window.BPDisplay.copy('不复权日 K 线（CNY）');
  const cal=btc?null:calendarData(v);
  const compact=page()==='profile'||page()==='market';return '<section class="pro-card bp-trend"><h2>'+headings+'</h2>'+period+label(v)+(btc?(v.gaps?.length?window.BPDisplay.copy('<p class="official-warn">返回序列有缺口，不画跨缺口连线，也不据此给出连续涨跌。</p>'):''):window.BPDisplay.copy('<p class="sub">不含当天；没有历史时点可用性证明，不能直接用作回测证据。</p>'))+
  (rs.length?window.BPMarketChart.render(rs,{btc,barMs:v.interval==='1m'?60000:3600000,calendar:cal,volumeUnit:btc?'BTC':v.quantity_unit,turnoverUnit:btc?'USDT':v.currency,terminal:page()==='market'})+'<p class="sub">'+esc(stamp(rs[0].t))+' → '+esc(stamp(rs.at(-1).t))+'</p>'+calendarLine(cal)+(compact?window.BPDisplay.copy('<details class="bp-bars"><summary>查看 ')+rs.length+window.BPDisplay.copy(' 条开高低收记录</summary>'):'')+'<div class="official-table"><table><thead><tr><th scope="col">'+(btc?window.BPDisplay.copy('收盘时间'):window.BPDisplay.copy('交易日'))+window.BPDisplay.copy('</th><th scope="col">开</th><th scope="col">高</th><th scope="col">低</th><th scope="col">收</th></tr></thead><tbody>')+rs.slice().reverse().map(r=>'<tr>'+[stamp(r.t),r.o,r.h,r.l,r.c].map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'+(compact?'</details>':''):window.BPDisplay.copy('<p>暂无可展示的收盘记录。</p>'))+'</section>';
 }
 function derivativeTools(){
  if(!derivativePage())return '';
  return '<section class="pro-card corporate-card" aria-labelledby="btc-swap-title"><header><div><h2 id="btc-swap-title">'+t('永续合约观察','Perpetual futures')+'</h2><p class="sub">'+t('OKX BTC/USDT 永续，与现货及账户分开；仅已授权公开数据。','OKX BTC/USDT perpetual, separate from spot and accounts; authorized public data only.')+'</p></div><button type="button" class="outline" data-official="btc-derivatives" aria-controls="btc-swap-output">'+t('刷新快照','Refresh snapshot')+'</button></header><div id="btc-swap-output"></div></section>';
 }
 function paintDerivatives(){
  const node=body.querySelector('#btc-swap-output'),button=body.querySelector('[data-official="btc-derivatives"]');
  if(!node||!button)return;
  node.setAttribute('aria-busy',String(derivativeState==='loading'));
  const labels={disabled:t('公开数据未授权，未发起请求。','Public data not enabled; no request made.'),paused:t('后台刷新已暂停。','Background refresh paused.'),waiting:t('等待公开数据快照。','Waiting for public snapshot.'),loading:t('正在后台获取公开数据。','Fetching public data in background.'),failed:t('本次刷新失败；如有旧值，仅为上次成功的观察。','Refresh failed; any displayed values are from the last successful observation.'),stale:t('快照已过期，不是实时数据。','Snapshot is stale, not live data.'),snapshot:t('最近公开数据快照。','Latest public snapshot.')};
  const intro='<p class="sub" role="status">'+esc(labels[derivativeState]||labels.waiting)+'</p>';
  if(!derivativesResult){node.innerHTML=intro;return;}
  const v=derivativesResult.data,o=v.open_interest,f=v.funding;
  const status=s=>({ok:t('已报告','Reported'),partial:t('部分字段缺失','Partial'),stale:t('时点陈旧','Stale'),unavailable:t('暂不可用','Unavailable')})[s]||t('暂不可用','Unavailable');
  const dec=v=>typeof v==='string'&&/^[+-]?[0-9]{1,24}(?:[.][0-9]{1,30})?$/.test(v)?v:'—';
  const statusLine=(item,title)=>'<h3>'+title+'</h3><p class="sub">'+esc(status(item.status))+(item.source_at?t(' · 源时点 ',' · Source time ')+esc(stamp(item.source_at)):'')+'</p>';
  const rate=v=>dec(v)==='—'?'—':esc(v)+t('（比率）',' (ratio)');
  const forecast=Number.isFinite(Date.parse(f.settlement_at))&&Date.parse(f.settlement_at)>Date.now()?f.forecast_rate:null;
  const received='<p class="sub">'+t('采集时点：','Retrieved: ')+esc(stamp(v.retrieved_at))+'</p>';
  node.innerHTML=intro+received+'<div class="corporate-group">'+statusLine(o,t('未平仓量','Open interest'))+
   (['ok','partial'].includes(o.status)?'<p>'+esc(dec(o.contracts))+t(' 张 · ',' contracts · ')+esc(dec(o.btc))+' BTC · '+esc(dec(o.usd))+' USD</p>':'')+
   '</div><div class="corporate-group">'+statusLine(f,t('资金费率','Funding rate'))+
   (['ok','partial'].includes(f.status)?'<p>'+t('预测费率：','Forecast: ')+rate(forecast)+' · '+esc(stamp(f.settlement_at??t('时点未提供','No settlement time')))+
   '</p><p>'+t('上次已结算费率：','Last settled rate: ')+rate(f.last_settled_rate)+'</p>':'')+
   '<p class="sub">'+t('持仓量不是净头寸，预测费率不是实际结算。缺失项不计为零。','Open interest is not net position; forecast is not realized funding. Missing values are not zero.')+'</p></div>';
 }
 function loadDerivatives(){if(derivativeVisible())derivativeCache.refresh();}
 const marketValue=(x,min=0)=>typeof x==='string'&&/^[0-9]{1,32}(?:[.][0-9]{1,24})?$/.test(x)&&Number.isFinite(Number(x))&&Number(x)>=min?Number(x):null;
 function quoteNumber(value,digits=6){
  return value===null?'—':new Intl.NumberFormat(document.documentElement.lang,{maximumFractionDigits:digits}).format(value);
 }
 function quoteMetrics(entries){
  return '<dl class="bp-quote-metrics">'+entries.map(([label,value,unit])=>
   '<div><dt>'+esc(label)+'</dt><dd>'+esc(quoteNumber(value,6))+(value!==null&&unit?' <small>'+esc(unit)+'</small>':'')+'</dd></div>').join('')+'</dl>';
 }
 function quoteTop(title,price,unit,state,change=''){
  return '<header class="bp-quote-top"><div><h2>'+esc(title)+'</h2><p class="bp-quote-price"><strong>'+esc(quoteNumber(price))+'</strong>'+(price===null?'':' <span>'+esc(unit)+'</span>')+change+'</p></div><span class="bp-quote-state">'+esc(state)+'</span></header>';
 }
 function alertCheck(q){return q?.market_alert_check==="unavailable"?'<p class="sub" role="status">'+t("本次行情已取得，但提醒规则检查失败。","Quote received; alert evaluation unavailable.")+'</p>':"";}
 function stockQuote(q,v,rs){
  const price=q?.quote_state==='reported'?marketValue(q.last_price,Number.MIN_VALUE):null;
  const hasQuote=price!==null, galaxy=q?.source==='Galaxy AmazingData';
  const state=!hasQuote?t('暂无报价','No quote'):stale(q)?t('上次快照','Last snapshot'):
    galaxy?t('来源时间已核验','Source timestamp verified'):t('批次快照','Batch snapshot');
  const closed=rs.at(-1), prefs=window.BPDisplay.prefs;
  const daily=closed?'<div class="bp-quote-period"><h3>'+t('最近已收盘交易日','Last closed session')+'</h3><span>'+esc(closed.t)+'</span></div>'+
   quoteMetrics([
    [t('开盘','Open'),marketValue(closed.o,Number.MIN_VALUE),'CNY'],[t('最高','High'),marketValue(closed.h,Number.MIN_VALUE),'CNY'],
    [t('最低','Low'),marketValue(closed.l,Number.MIN_VALUE),'CNY'],[t('收盘','Close'),marketValue(closed.c,Number.MIN_VALUE),'CNY'],
    ...(prefs.volume?[[t('成交量','Volume'),marketValue(closed.q),v.quantity_unit==='share'?t('股','shares'):'']]:[]),
    ...(prefs.turnover?[[t('成交额','Turnover'),marketValue(closed.a),'CNY']]:[])
   ])+
   '<p class="sub">'+(esc(v.source))+
   ' · '+(stale(v)?t('历史日线已偏旧','Older historical bars'):t('不复权日线，非今日盘中','Unadjusted daily bar, not today’s intraday data'))+'</p>':'';
  const warning=!hasQuote?t('源未返回有效报价，不能据此判断停牌或休市。','No usable quote returned; this does not establish a halt or market closure.'):
    galaxy?t('盘中快照，不是逐笔行情。','Intraday snapshot, not tick-by-tick data.'):
    t('提供商批次不是个股报价时间。','The provider batch timestamp is not the instrument quote timestamp.');
  return '<section class="pro-card bp-quote bp-quote-professional">'+quoteTop(t('A 股报价','A-share quote'),price,'CNY',state)+
   (q?label(q):'')+'<p class="sub">'+warning+' '+t('当前快照不提供可核验的当日涨跌、盘中开高低和盘口。','This snapshot does not provide verified session change, intraday OHLC or market depth.')+'</p>'+alertCheck(q)+daily+'</section>';
 }
 function spotQuote(ticker){
  const price=marketValue(ticker.last_price,Number.MIN_VALUE), open=marketValue(ticker.open_24h,Number.MIN_VALUE);
  const delta=price!==null&&open!==null?100*(price/open-1):null;
  const change=delta===null||!Number.isFinite(delta)?'':'<span class="bp-quote-change'+(delta>0?' up':delta<0?' down':'')+'">'+
   (delta>0?'+':'')+esc(quoteNumber(delta,2))+'% · '+t('24 小时','24h')+'</span>';
  const prefs=window.BPDisplay.prefs;
  const expired=stale(ticker)||Date.now()-Date.parse(ticker.ticker_generated_at)>=60000;
  return '<section class="pro-card bp-quote bp-quote-professional bp-spot-ticker">'+quoteTop(t('BTC/USDT 现货快照','BTC/USDT spot snapshot'),price,'USDT',
   expired?t('快照已过时','Stale snapshot'):t('公开快照','Public snapshot'),change)+
   '<p class="sub">OKX · '+t('快照时间 ','Snapshot at ')+esc(stamp(ticker.ticker_generated_at))+
   ' · '+t('获取于 ','Retrieved at ')+esc(stamp(ticker.retrieved_at))+'</p><div class="bp-quote-period"><h3>'+
   t('滚动 24 小时','Rolling 24 hours')+'</h3></div>'+quoteMetrics([
    [t('开盘','Open'),open,'USDT'],
    [t('最高','High'),marketValue(ticker.high_24h,Number.MIN_VALUE),'USDT'],
    [t('最低','Low'),marketValue(ticker.low_24h,Number.MIN_VALUE),'USDT'],
    ...(prefs.volume?[[t('成交量','Volume'),marketValue(ticker.volume_24h_btc),'BTC']]:[]),
    ...(prefs.turnover?[[t('成交额','Turnover'),marketValue(ticker.turnover_24h_usdt),'USDT']]:[])
   ])+'<p class="sub">'+t('24 小时涨跌相对滚动开盘价，不是自然日涨跌；快照不等于逐笔成交或已闭合 K 线。',
     '24h change is relative to the rolling open, not a calendar-day change. A snapshot is not a tick feed or a closed candle.')+'</p>'+alertCheck(ticker)+'</section>';
 }
 function paint(){
  const out=body.querySelector('#official-output');if(!out)return;
  const periodFocus=out.contains(document.activeElement)&&document.activeElement.matches('[data-official="btc-period"]');
  const btc=kind==='crypto',q=results.a_quote?.data,v=results[btc?cryptoSeries():'a_daily']?.data,rs=rows(v),valid=btc||stock.test(symbol);
  const errors=Object.entries(results).filter(([,x])=>x.error).map(([a,x])=>'<p>'+(a==='a_quote'?window.BPDisplay.copy('报价'):a==='a_daily'?window.BPDisplay.copy('日线'):a==='btc_ticker'?t('现货快照','Spot snapshot'):window.BPDisplay.copy('现货小时线'))+'：'+esc(x.error)+'。</p>').join('');
  const ticker=results.btc_ticker?.data;
  const spot=ticker?spotQuote(ticker):'';
  const summary=report?(q?.quote_state==='reported'&&usable(q.last_price)?window.BPDisplay.copy('<p>最近报价：')+esc(q.last_price)+' '+currency()+'。'+(stale(q)?window.BPDisplay.copy('这是先前取得的报价。'):q.source==='Galaxy AmazingData'?window.BPDisplay.copy('银河行情时间：')+esc(stamp(q.symbol_time))+'。':window.BPDisplay.copy('没有可验证的单标的时间戳。'))+'</p>':'')+
   (rs.length?window.BPDisplay.copy('<p>数据源提供了 ')+rs.length+window.BPDisplay.copy(' 条可展示的收盘记录；最后一条为 ')+esc(stamp(rs.at(-1).t))+window.BPDisplay.copy('，收盘价 ')+esc(rs.at(-1).c)+' '+currency()+'。'+(stale(v)?window.BPDisplay.copy('该序列已经偏旧。'):'')+'</p>':'')+
   (!rs.length&&!(q?.quote_state==='reported'&&usable(q.last_price))?window.BPDisplay.copy('<p>暂无可用于生成摘要的行情。</p>'):''):'';
  out.innerHTML='<p role="status" class="sub">'+esc(validation||(loading?window.BPDisplay.copy('正在读取行情…'):!valid?(page()==='market'?'':window.BPDisplay.copy('输入实际 A 股代码后读取。')):''))+'</p>'+errors+spot+
   (!btc&&(q||rs.length)?stockQuote(q,v,rs):'')+
   (page()==='chat'&&valid?window.BPDisplay.copy('<section class="pro-card"><h2>行情摘要</h2><p class="sub">摘要基于当前报价和已收盘 K 线，不含财报分析或投资建议，不会保存到历史会话。</p><button type="button" class="outline" data-official="report" ')+(loading?'disabled':'')+window.BPDisplay.copy('>生成行情摘要</button>')+summary+'</section>':'')+
   series(v,rs,btc);
  if(periodFocus)out.querySelector('[data-official="btc-period"][aria-pressed="true"]')?.focus({preventScroll:true});
  paintCorporate();paintBao();paintDerivatives();paintFiling();paintStockSearch();paintTerminalWatch();derivativeCache.scan();
 }
 function rail(){
  const out=document.querySelector('[data-watch-count]');if(out)out.textContent=String(watch.size);

 }
 let drawerFilter='all',drawerFind='';
 const drawer=()=>body.querySelector('[data-market-watch-drawer]');
 function paintDrawer(){
  const d=drawer(),out=d?.querySelector('[data-drawer-rows]');if(!out||!d.open)return;
  const q=drawerFind.trim().normalize('NFKC').toUpperCase();
  const rows=[...watch].reverse().filter(k=>(drawerFilter==='all'||(drawerFilter==='crypto')===isCryptoKey(k))&&
   (!q||k.includes(q)||displayName(k).normalize('NFKC').toUpperCase().includes(q)));
  d.querySelectorAll('[data-drawer-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.drawerFilter===drawerFilter)));
  const meta=d.querySelector('[data-drawer-count]');meta.textContent=rows.length+t(' 个匹配',' matches');
  const focused=out.contains(document.activeElement)?document.activeElement.dataset.symbol:null;
  out.innerHTML=rows.length?rows.map(k=>'<li><button type="button" data-official="drawer-pick" data-symbol="'+esc(k)+'"'+(currentKey()===k?' aria-current="true"':'')+'><span><b>'+esc(displayName(k))+'</b><small>'+esc(venueLabel(k))+'</small></span><span aria-hidden="true">›</span></button></li>').join(''):
   '<li class="sub">'+(watch.size?t('没有符合条件的自选。','No matching watchlist items.'):t('还没有自选。可从「管理自选」添加。','No watchlist items. Add them in Manage watchlist.'))+'</li>';
  if(focused)out.querySelector('[data-symbol="'+CSS.escape(focused)+'"]')?.focus({preventScroll:true});
 }
 function drawerShell(){
  const chips=[['all',t('全部','All')],['stock',t('A 股','A-shares')],['crypto',t('加密货币','Crypto')]];
  return '<dialog class="bp-market-drawer" data-market-watch-drawer aria-labelledby="bp-drawer-title"><header><div><h2 id="bp-drawer-title">'+t('我的自选','Watchlist')+'</h2><p class="sub">'+t('选择标的，在当前行情页看走势。','Select an instrument to view it without leaving Markets.')+'</p></div><button type="button" class="outline" data-official="close-market-watch" aria-label="'+t('关闭自选','Close watchlist')+'">×</button></header><div class="bp-drawer-controls"><label for="bp-drawer-input">'+t('筛选现有自选','Filter your watchlist')+'</label><input type="search" id="bp-drawer-input" data-drawer-input maxlength="40" autocomplete="off" placeholder="'+t('按名称或代码筛选','Name or ticker')+'"><div class="bp-filters" aria-label="'+t('市场筛选','Market filter')+'">'+chips.map(([k,l])=>'<button type="button" data-official="drawer-filter" data-drawer-filter="'+k+'">'+l+'</button>').join('')+'</div></div><p class="sub bp-drawer-count" role="status" data-drawer-count></p><ul class="bp-drawer-rows" data-drawer-rows></ul><footer><button type="button" class="outline" data-page="watch">'+t('管理自选','Manage watchlist')+'</button></footer></dialog>';
 }

 function marketWatchKeys(){
  return [...watch].filter(k=>kind==='crypto'?isCryptoKey(k):stock.test(k));
 }
 function terminalWatchRows(){
  const keys=[...watch],slice=window.BPPageSections.paginate(keys,terminalWatchPage,'terminal-watch',8);terminalWatchPage=slice.index;
  const rows=slice.items.map(key=>{
   const picked=marketSection==='instrument'&&key===currentKey();
   return '<li><button type="button" data-official="market-watch-pick" data-symbol="'+esc(key)+'" aria-pressed="'+picked+'" class="bp-terminal-watch-row">'+
    '<span class="bp-terminal-watch-identity"><b data-terminal-watch-name>'+esc(displayName(key))+'</b><small>'+esc(isCryptoKey(key)?'BTC/USDT':key)+' · '+esc(venueLabel(key))+'</small></span>'+
    watchQuoteCell(key,true)+'</button></li>';
  }).join('');
  return '<div class="bp-terminal-watch-caption"><span>'+t('标的','Instrument')+'</span><span>'+t('最近报价','Last quote')+'</span></div>'+
   (rows?'<ul class="bp-terminal-watch-rows">'+rows+'</ul>':'<p class="sub bp-terminal-watch-empty">'+t('尚无自选标的。','No watchlist instruments yet.')+'</p>')+slice.controls;
 }
 function terminalWatch(){
  const expanded=terminalWatchExpanded??window.matchMedia('(min-width: 1050px)').matches;
  return '<aside class="bp-terminal-watch-panel" aria-label="'+t('行情自选','Market watchlist')+'">'+
   '<details data-terminal-watch'+(expanded?' open':'')+'><summary><span>'+t('自选列表','Watchlist')+'</span><small data-terminal-watch-count>'+watch.size+'</small></summary>'+
   '<div data-terminal-watch-list>'+terminalWatchRows()+'</div><footer><p class="sub">'+'<span data-watch-retention></span> · '+t('价格以最近成功快照为准，点击查看详情。','Last successful quotes. Select for details.')+'</p>'+
   '<div class="bp-terminal-watch-actions"><button type="button" class="outline" data-page="watch">'+t('管理自选','Manage watchlist')+'</button></div></footer></details></aside>';
 }
 function paintTerminalWatch(rebuild=false){
  const panel=body.querySelector('[data-terminal-watch]');
  if(!panel)return;
  const list=panel.querySelector('[data-terminal-watch-list]');
  if(rebuild){
   const focused=list.contains(document.activeElement)?document.activeElement.dataset.symbol:null;
   list.innerHTML=terminalWatchRows();
   if(focused)list.querySelector('[data-symbol="'+CSS.escape(focused)+'"]')?.focus({preventScroll:true});
  }
  panel.querySelector('[data-terminal-watch-count]').textContent=String(watch.size);
  for(const btn of list.querySelectorAll('[data-official="market-watch-pick"]')){
   const key=btn.dataset.symbol,active=marketSection==='instrument'&&key===currentKey();
   btn.setAttribute('aria-pressed',String(active));

  }
  paintWatchQuotes();
 }
 function ensureMarketSelection(){
  if(kind!=='stock'||stock.test(symbol)&&(!automaticStock||watch.has(automaticStock)))return false;
  const first=marketWatchKeys()[0]??'';
  if(symbol===first)return false;
  select(first);automaticStock=first;return true;
 }
 function drawMarket(){
  const picked=kind==='crypto'||stock.test(symbol);
  const instrument='<section id="market-instrument" class="bp-context-search" aria-labelledby="market-instrument-title" tabindex="-1">'+
   '<header class="bp-market-instrument-head"><div><span class="bp-terminal-mode">'+t('标的行情','Instrument quotes')+'</span><h2 id="market-instrument-title"><span data-market-instrument-name>'+esc(picked?name():t('选择标的','Select instrument'))+'</span>'+
   (picked?'<small>'+esc(kind==='crypto'?'BTC/USDT':symbol)+'</small>':'')+'</h2></div>'+
   (kind==='stock'?'<div class="bp-terminal-symbol-search">'+searchForm(input)+'</div>':'')+
   '<div class="toggle" aria-label="'+t('标的市场','Instrument market')+'"><button type="button" data-official="stock" aria-pressed="'+(kind==='stock')+'">'+t('A 股','A-shares')+'</button><button type="button" data-official="crypto" aria-pressed="'+(kind==='crypto')+'">'+t('加密货币','Crypto')+'</button></div></header>'+
   (kind==='stock'?'<div id="official-stock-results"></div>':'')+
   '<div id="official-output" class="official-output"></div></section>';
  body.innerHTML='<div class="official-workspace bp-market-dashboard"><header class="bp-terminal-header"><div><h1 id="official-title" tabindex="-1">'+t('行情终端','Market terminal')+'</h1><p class="sub">'+t('指数、标的与全球宏观 · 只读来源与时点','Indices, instruments and macro · read-only sources and timestamps')+'</p></div>'+
   '<div class="bp-terminal-header-actions"><span class="bp-terminal-tag">'+t('只读行情','Read-only markets')+'</span><button class="outline bp-drawer-open" type="button" data-official="open-market-watch" aria-haspopup="dialog">'+t('打开自选','Open watchlist')+'</button></div></header>'+
   '<div class="bp-terminal-grid">'+terminalWatch()+
   window.BPPageSections.render('market',t('行情分类','Market sections'),[
    ['overview',t('市场概览','Market overview'),'<section data-market-board></section>'],
    ['instrument',t('标的行情','Instrument quotes'),instrument],
    ['macro',t('全球宏观','Global macro'),'<section data-market-macro></section>'],
   ],marketSection)+'</div>'+drawerShell()+'</div>';
  paint();void refreshWatchQuotes();
 }
 let autoQuote=null;
 const shanghai=new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Shanghai',weekday:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
 function canPollStock(now){
  const part=Object.fromEntries(shanghai.formatToParts(now).map(p=>[p.type,p.value]));
  const minute=Number(part.hour)*60+Number(part.minute);
  return !['Sat','Sun'].includes(part.weekday)&&(minute>=570&&minute<690||minute>=780&&minute<900);
 }
 async function pollMarketQuote(){
  if(page()!=='market'||marketSection!=='instrument'||document.hidden||kind!=='stock'||!stock.test(symbol)||loading||stockSearchRequest||autoQuote||watch.has(symbol)||!canPollStock(new Date()))return;
  const ctl=autoQuote=new AbortController(), target=symbol, version=round;
  try{
   const result=await one('a_quote',target,ctl.signal);
   if(!ctl.signal.aborted&&page()==='market'&&!document.hidden&&symbol===target&&version===round){
    results={...results,a_quote:result};
    paint();
   }
  }finally{if(autoQuote===ctl)autoQuote=null;}
 }
 // Refresh only the active detail; overview owns its own index and crypto snapshots.
 let minutePoll=null;
 function stopMinutePoll(){minutePoll?.abort();minutePoll=null;}
 async function pollCryptoMinute(){
  if(page()!=='market'||marketSection!=='instrument'||document.hidden||kind!=='crypto'||
     btcPeriod!=='1m'||loading||minutePoll||body.querySelector('.bp-price-chart:hover, [data-market-interaction]:focus-within'))return;
  const before=results.btc_spot_1m?.data, ctl=minutePoll=new AbortController(), version=round;
  try{
   const next=await one('btc_spot_1m','',ctl.signal);
   if(ctl.signal.aborted||version!==round||page()!=='market'||marketSection!=='instrument'||document.hidden)return;
   if(next.data){
    if(next.data.latest_closed_at!==before?.latest_closed_at||next.data.freshness!==before?.freshness){
     results={...results,btc_spot_1m:next};paint();
    }
   }else if(before&&before.freshness!=='stale'){
    results={...results,btc_spot_1m:{data:{...before,freshness:'stale',fallback_source:'last_good_memory'},error:next.error}};
    paint();
   }
  }finally{if(minutePoll===ctl)minutePoll=null;}
 }
 setInterval(pollMarketQuote,60000);
 setInterval(pollCryptoMinute,60000);
 document.addEventListener('visibilitychange',()=>{if(document.hidden){autoQuote?.abort();stopMinutePoll();}derivativeCache.scan();});
 document.addEventListener('bp:market-select-btc',()=>{
  if(page()!=='market')return;
  if(kind!=='crypto'){select('BTC-USDT');marketSection='instrument';rerender();}
  else window.BPPageSections.activate(body.querySelector('[data-page-sections="market"]'),'instrument');
  body.querySelector('#market-instrument')?.focus({preventScroll:true});
 });
 body.addEventListener('bp:page-section',e=>{
  const {group,key}=e.detail;
  if(group==='market'){
   marketSection=key;
   if(key!=='instrument'){autoQuote?.abort();stopMinutePoll();paintTerminalWatch();}
   else{
    if(ensureMarketSelection()){drawMarket();body.querySelector('#market-tab-instrument')?.focus({preventScroll:true});}
    if(!loading&&!Object.keys(results).length)load();
    paintTerminalWatch();queueLabels();
   }
  }
  if(group==='profile'){profileSection=key;derivativeCache.scan();}
 });
 document.addEventListener('bp:market-btc-snapshot',e=>{
  if(page()!=='market'||kind!=='crypto'||loading||!scope('btc_ticker',e.detail,''))return;
  results={...results,btc_ticker:{data:e.detail}};paint();
 });

 function draw(){
  const p=page();
  if(p!=='profile')derivativeCache.pause();
  if(p!=='chat')research?.stopVoice();
  if(p!=='market'){autoQuote?.abort();autoQuote=null;stopMinutePoll();}
  if(!corpPage()){if(corporateRequest)stopCorporate(true);resetFiling();}
  if(!baoPage()&&baoRequest)stopBao(true);
  if(p==='watch'){
   if(!suspended){stopStockSearch();stop();stopCorporate(true);stopBao(true);suspended=true;}
   watchPage();queueLabels();return true;
  }
  if(adding){adding=false;watchQuery='';stopStockSearch();}
  if(!pages[p]){if(!suspended){stopStockSearch();restoreReport=report;stop();stopCorporate(true);suspended=true;}return false;}
  if(p==='chat'){
   if(suspended){suspended=false;restoreReport=false;}
   body.innerHTML='<div class="bp-chat-workspace"></div>';
   research?.mount(body.firstElementChild,currentKey());
   return true;
  }
  if(p==='market'){
   const resumed=suspended, selected=marketSection==='instrument'&&ensureMarketSelection();
   suspended=false;restoreReport=false;drawMarket();
   if(marketSection==='instrument'){
    if(selected||resumed||!loading&&!Object.keys(results).length)load();
    queueLabels();
   }
   return true;
  }
  body.innerHTML='<div class="official-workspace'+(p==='profile'?' bp-profile':'')+'">'+(p==='profile'?profileHead():'<header class="pro-title"><div class="eyebrow">'+pages[p]+window.BPDisplay.copy(' · 行情数据</div><h1 id="official-title" tabindex="-1">')+esc(name())+'</h1><p class="sub">'+(p==='profile'?window.BPDisplay.copy('查看同一标的的报价与历史行情，按需读取财报和公告。'):p==='chat'?t('先选标的，再用公开市场依据做研究。','Choose an instrument to research with public market evidence.'):window.BPDisplay.copy('仅显示所选标的的行情。'))+'</p></header>')+
   window.BPDisplay.copy('<div class="official-controls"><div class="toggle" aria-label="市场"><button type="button" data-official="stock" aria-pressed="')+(kind==='stock')+window.BPDisplay.copy('">A 股</button><button type="button" data-official="crypto" aria-pressed="')+(kind==='crypto')+window.BPDisplay.copy('">加密货币</button></div>')+
   (kind==='stock'?window.BPDisplay.copy('<form id="official-stock-form"><label for="official-symbol">股票名称或代码</label><input id="official-symbol" aria-describedby="official-stock-help" aria-controls="official-stock-results" autocomplete="off" maxlength="24" placeholder="如 平安、6013" value="')+esc(input)+window.BPDisplay.copy('"><button type="submit" class="outline">搜索</button><span id="official-stock-help" class="sub">支持部分代码和简称</span></form>'):'')+
   ((kind==='crypto'||stock.test(symbol))?window.BPDisplay.copy('<button type="button" class="outline" data-official="refresh">刷新行情</button>'):'')+'</div>'+(kind==='stock'?'<div id="official-stock-results"></div>':'')+profileSections()+'</div>';
  paint();
  if(suspended){suspended=false;const prior=restoreReport;restoreReport=false;load();report=prior;paint();}
  derivativeCache.scan();return true;
 }
 body.addEventListener('toggle',e=>{if(e.target.matches('[data-terminal-watch]'))terminalWatchExpanded=e.target.open;},true);
 body.addEventListener('input',e=>{if(e.target.matches('[data-drawer-input]')){drawerFind=e.target.value;paintDrawer();return;}if(e.target.id==='official-symbol'){if(page()==='watch')watchQuery=e.target.value;else input=e.target.value;stopStockSearch();paintStockSearch();}});
 body.addEventListener('submit',e=>{
  if(e.target.id==='filing-version-form'){e.preventDefault();loadFiling(e.target.querySelector('input').value);return;}
  if(e.target.id!=='official-stock-form')return;
  e.preventDefault();const query=(page()==='watch'?watchQuery:input).normalize('NFKC').trim();
  if(!query){stopStockSearch();stockSearchResult={error:window.BPDisplay.copy('请输入股票代码或名称。')};paintStockSearch();return;}
  if(page()!=='watch'&&stock.test(query.toUpperCase())){openStock(query.toUpperCase());return;}
  searchStock(query);
 });
 function select(key){if(!isCryptoKey(key))automaticStock='';stopStockSearch();resetFiling();profileSection='quote';kind=key==='BTC-USDT'?'crypto':'stock';if(kind==='stock'){symbol=key;input='';}validation='';stopCorporate(true);stopBao(true);stop();}
 document.addEventListener('click',e=>{
  const sidePager=e.target.closest('[data-pager="terminal-watch"]');
  if(sidePager&&page()==='market'){const old=terminalWatchPage;terminalWatchPage=Number(sidePager.dataset.index);paintTerminalWatch(true);window.BPPageSections.pagerFocus('terminal-watch',terminalWatchPage+(terminalWatchPage-old));return;}
  const pager=e.target.closest('[data-pager="watch"]');
  if(pager&&page()==='watch'){const old=watchIndex;watchIndex=Number(pager.dataset.index);watchPage();window.BPPageSections.pagerFocus('watch',watchIndex+(watchIndex-old));return;}
  const b=e.target.closest('[data-official]');if(!b)return;
  switch(b.dataset.official){
   case 'choose-stock':{
    const code=b.dataset.symbol,r=stockSearchResult?.items?.find(x=>x.symbol===code);if(!r)break;
    names.set(code,r.name);if(watch.has(code))persistNames();if(page()==='watch')addKey(code);else openStock(code);break;
   }
   case 'open-market-watch':{
    const d=drawer();if(!d||d.open)return;
    drawerFind='';drawerFilter='all';d.querySelector('[data-drawer-input]').value='';d.showModal();
    d.addEventListener('close',()=>{if(page()==='market'&&d.isConnected&&b.isConnected)b.focus({preventScroll:true});},{once:true});
    paintDrawer();queueLabels();d.querySelector('[data-drawer-input]').focus();break;
   }
   case 'close-market-watch':drawer()?.close();break;
   case 'drawer-filter':if(drawer()?.open&&['all','stock','crypto'].includes(b.dataset.drawerFilter)){drawerFilter=b.dataset.drawerFilter;paintDrawer();}break;
   case 'btc-period':{
    const period=b.dataset.period;
    if(kind!=='crypto'||!['market','profile'].includes(page())||!['1H','1m'].includes(period)||btcPeriod===period)return;
    btcPeriod=period;void load();break;
   }
   case 'market-watch-pick':{
    const key=b.dataset.symbol;if(page()!=='market'||!watch.has(key))return;
    if(marketSection==='instrument'&&key===currentKey())return;
    select(key);marketSection='instrument';rerender();
    const chosen=body.querySelector('[data-official="market-watch-pick"][aria-pressed="true"]');
    chosen?.focus({preventScroll:true});break;
   }
   case 'drawer-pick':{
    const d=drawer(), key=b.dataset.symbol;if(!d?.open||!watch.has(key))return;
    d.close();select(key);marketSection='instrument';rerender();
    const detail=body.querySelector('#market-instrument');detail?.focus({preventScroll:true});detail?.scrollIntoView({block:'start'});break;
   }
   case 'begin-add':adding=true;addMarket=watchFilter==='crypto'?'crypto':'stock';watchQuery='';stopStockSearch();rerender();(body.querySelector('#official-symbol')||body.querySelector('[data-official="finish-add"]'))?.focus();break;
   case 'finish-add':adding=false;watchQuery='';stopStockSearch();rerender();focusAction('begin-add');break;
   case 'watch-filter':watchFilter=b.dataset.filter;watchIndex=0;rerender();body.querySelector('[data-filter="'+watchFilter+'"]')?.focus();break;
   case 'add-market':addMarket=b.dataset.market;watchQuery='';stopStockSearch();rerender();(body.querySelector('#official-symbol')||body.querySelector('[data-market="crypto"]'))?.focus();break;
   case 'add-btc':addKey('BTC-USDT');break;
   case 'remove-watch':if(watch.has(b.dataset.symbol))removeKey(b.dataset.symbol);break;
   case 'undo-watch':undoRemove();break;
   case 'stock':case 'crypto':if(kind!==b.dataset.official){stopStockSearch();resetFiling();kind=b.dataset.official;validation='';stopCorporate(true);stopBao(true);stop();rerender();if(page()!=='market')load();body.querySelector('[data-official="'+kind+'"]')?.focus();}break;
   case 'save-watch':{const k=currentKey();if(watch.has(k))removeKey(k);else addKey(k);break;}
   case 'rail-watch':case 'open-watch':{
    const key=b.dataset.symbol;if(!watch.has(key))return;
    const wasSuspended=suspended;notice='';undo=null;restoreReport=false;select(key);navigate('profile');if(!wasSuspended)load();body.querySelector('#official-title')?.focus();break;
   }
   case 'refresh':if(!corporateRequest&&!baoRequest){validation='';load();}break;
   case 'corporate':loadCorporate();break;
   case 'corporate-quarter':loadCorporate('quarterly');break;
   case 'corporate-events':loadCorporate('events');break;
   case 'baostock':loadBao();break;
   case 'btc-derivatives':loadDerivatives();break;
   case 'report':report=true;paint();body.querySelector('[data-official="report"]')?.focus();break;
  }
 });
 body.addEventListener('keydown',e=>{if(e.key==='Escape'&&drawer()?.open){e.preventDefault();drawer()?.close();return;}if(page()==='watch'&&adding&&e.key==='Escape'){e.preventDefault();adding=false;watchQuery='';stopStockSearch();rerender();focusAction('begin-add');}});
 document.addEventListener('bp:workspace-status',()=>queueMicrotask(()=>{
  const latest=window.BPWorkspace.get('watch'), prev=[...watch];
  const changed=latest.symbols.length!==prev.length||latest.symbols.some((key,i)=>key!==prev[i]);
  const renamed=Object.entries(latest.names).some(([key,value])=>names.get(key)!==value);
  if(!changed&&!renamed)return;
  if(changed){watchQuoteGeneration++;watch.clear();for(const key of latest.symbols)watch.add(key);for(const key of watchQuotes.keys())if(!watch.has(key))watchQuotes.delete(key);void refreshWatchQuotes();}
  for(const [key,value] of Object.entries(latest.names))names.set(key,value);
  rail();
  if(page()==='market'&&marketSection==='instrument')rerender();
  else if(page()==='market')paintTerminalWatch(true);
 }));
 document.addEventListener('bp:live-settings-changed',()=>{watchQuoteGeneration++;watchQuotes.clear();paintWatchQuotes();void refreshWatchQuotes();stopCorporate(true);stopBao(true);stop();if(pages[page()]&&!suspended&&(page()!=='market'||marketSection==='instrument'))load();derivativeCache.scan();});
 document.addEventListener('bp:research-select-history',event=>{
  const {symbol:key,id}=event.detail||{};
  if(page()!=='chat'||typeof key!=='string'||!(stock.test(key)||isCryptoKey(key))||typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id))return;
  if(currentKey()!==key){
   select(key);rerender();
  }
 });
 return {draw,rail,researchAction:(action,trigger)=>research?.action(action,trigger)};
};
