
'use strict';
window.MakeSidebar=function(ctx){
 const { $,E,now,assets,icon,btn,s,store,persistNow,render,toast,controls,proTitle,proContext }=ctx;
 const shared=[['chat','研究员','msg'],['profile','标的档案','layers'],['watch','观察清单','check'],['journal','研究日志','note']];
 const tools=[['market','行情','up'],['lab','证据对照','layers'],['backtest','回测','clock'],['strategy','策略','file']];
 const knownPro=new Set([...tools.map(([k])=>k),'connections','portfolio']);
 const labels=Object.fromEntries([...shared,...tools,['connections','账户连接'],['portfolio','样例资产'],['preferences','数据与设置']]);
 if(!Array.isArray(store.watch))store.watch=assets.map(a=>a.id);
 if(!Array.isArray(store.notes))store.notes=[];
 if(!Array.isArray(store.evidenceComparisons))store.evidenceComparisons=[];
 if(!store.prefs||typeof store.prefs!=='object')store.prefs={};
 let watchMarket='all',filter='',lab='full';
 const media=matchMedia('(max-width: 730px)');
 const narrow=()=>media.matches;
 const inWatch=id=>store.watch.includes(id);
 const groupHead=t=>`<div class="rail-caption">${t}</div>`;
 const menu=(id,l,i,k='propage',v=id)=>`<button class="rail-item" data-action="${k}" data-v="${v}" title="${l}" ${k==='propage'&&s.page===id?'aria-current="page"':''}>${icon(i,17)}<span>${l}</span></button>`;
 const activeScope=()=>now().id==='BTC'?'crypto':'stock';
 function header(){
 const a=now(),market=s.railMarket||activeScope(),desk=s.tier==='desk';
 const candidates=assets.filter(x=>inWatch(x.id)&&(market==='crypto'?x.id==='BTC':x.id!=='BTC'));
 const railShown=narrow()?!!s.railMobile:!s.railFold;
 document.body.classList.toggle('rail-fold',!!s.railFold);
 document.body.classList.toggle('rail-mobile-open',!!s.railMobile);
 $('#rail').innerHTML=`<div class="rail-brand"><img src="/workbench/brand/mark-mono.svg" alt="" width="36" height="36"><span>价格之外<small>BeyondPrice</small></span><button class="square mobile-close" data-action="railfold" aria-label="收起侧栏">${icon('close',16)}</button></div>
 <div class="rail-tier" title="专业显示更多工具，不需付费或账号">${controls('布局切换','tier',[['learn','入门'],['desk','专业']],s.tier)}</div>
 <nav class="rail-nav" aria-label="工作台">
 ${groupHead('工作区')}${shared.map(([id,l,i])=>menu(id,id==='chat'&&desk?'AI 投研':l,i)).join('')}

 ${groupHead('资料')}${menu('dataset','数据','layers','previewdata','-1')}${menu('research-note','样例研报','file','previewreport','-1')}
 ${desk?groupHead('专业工具')+tools.map(([id,l,i])=>menu(id,l,i)).join('') +menu('portfolio','样例资产','layers')+(window.BeyondPreviewConnections?menu('connections','账户连接','external'):''):''}
 </nav>
 <section class="rail-watch" aria-label="我的自选"><div class="rail-watch-head"><b>我的自选</b><button data-action="propage" data-v="watch" class="square" title="管理自选" aria-label="管理自选">${icon('plus',17)}</button></div>
 ${controls('自选市场筛选','railmarket',[['stock','A 股'],['crypto','加密货币']],market)}
 <div class="rail-list">${candidates.length?candidates.map(x=>`<button data-action="railasset" data-v="${x.id}" aria-pressed="${a.id===x.id}"><span><b>${x.name}</b><small>${x.code}${x.empty?' · 缺资料':''}</small></span><span><b>${x.price}</b><small class="${x.empty?'sub':x.change.startsWith('+')?'rising':'falling'}">${x.empty?'未提供':x.change}</small></span></button>`).join(''):'<p class="sub">这个市场还没有自选。</p>'}</div></section>
 <div class="rail-foot">${menu('preferences','数据与设置','note')}<p>只读合成样本 · 不联网</p></div>`;
 $('#brandbar').innerHTML=`<div class="trail"><button data-action="railfold" class="square rail-toggle" aria-label="${railShown?'收起侧栏':'展开侧栏'}" aria-expanded="${railShown}" aria-controls="rail">${icon('rail',17)}</button><span>价格之外</span>${icon('chev',13)}<strong>${s.page==='chat'&&desk?'AI 投研':labels[s.page]||'研究员'}</strong></div>
 <div class="bar-right"><button type="button" data-action="live-source" class="live-market-trigger" aria-haspopup="dialog">真实数据与账户</button><span class="pill live-clue"><i></i>工作台样例 · 独立于真实数据</span></div>`;
 }
 function profile(){
 const a=now(),p=store.valuation?.[a.id]||{eps:2.8,mult:16},enabled=a.id==='BP01';
 const calc=enabled?`<div class="calc-form"><label>每股收益假设（元）<input id="valuation-eps" type="number" step="0.01" min="0.1" max="50" value="${E(p.eps)}"></label><label>市盈率中枢（倍）<input id="valuation-mult" type="number" step="1" min="3" max="80" value="${E(p.mult)}"></label>${btn('svaluation','计算假设区间',undefined,'primary','arrow')}</div><div class="comparison"><strong>${(p.eps*(p.mult-2)).toFixed(2)} – ${(p.eps*(p.mult+2)).toFixed(2)} 元</strong><p>每股收益 ×（中枢 ± 2 倍）。这是教学情景，不是目标价、历史估值或收益预测。</p></div>`:a.empty?'<p class="sub">没有可核对的财报数据，暂不计算估值。</p>':'<p class="sub">BTC 不适用公司市盈率；只核对同一场所和时点的报价与成交量。</p>';
 return proTitle('当前标的', '标的档案','快速看清对象、资料时点和估值假设，不把猜测当事实。')+proContext()+`<div class="sidebar-split"><section class="pro-card"><div class="pro-row"><div><h2>${a.name}</h2><p class="sub">${a.code} · ${a.type}</p></div><span class="pill">${a.empty?'暂无资料':'合成样本'}</span></div>
 <div class="scope-card"><b>价格快照</b><p>${a.stamp}</p></div>
 ${a.empty?'<p class="sub">没有行情或原文，暂不输出结论。</p>':`<div class="scope-card"><b>下一步核对</b><p>${a.next}</p></div>`}
 <div class="preview-actions">${btn('propage','去研究员','chat','primary','msg')}${btn('previewdata','浏览数据',-1,'outline','layers')}${btn('previewreport','样例研报',-1,'outline','file')}</div></section>
 <section class="pro-card"><h2>估值假设</h2>${calc}</section></div>`;
 }
 function watch(){
 const filtered=assets.filter(a=>(watchMarket==='all'||(watchMarket==='crypto'?a.id==='BTC':a.id!=='BTC'))&&(!filter||[a.name,a.code,a.market].join(' ').toLowerCase().includes(filter.toLowerCase())));
 return proTitle('市场与自选', '观察清单','筛选不会切换当前研究对象。选定标的后，再去看资料或继续问。')+`<section class="pro-card">
 <div class="pro-row">${controls('观察清单市场','swatchmarket',[['all','全部'],['stock','A 股'],['crypto','加密货币']],watchMarket)}<input id="watch-search" type="search" maxlength="40" value="${E(filter)}" placeholder="搜索名称或代码" aria-label="搜索观察清单"></div>
 <div class="watch-rows">
 ${filtered.length?filtered.map(a=>`<article class="watch-row"><div><b>${a.name}</b><small>${a.code} · ${a.market}</small></div><span class="pill">${a.empty?'缺资料':'样本可查'}</span>
 <span class="wprice"><b>${a.price}</b> <small class="${a.empty?'sub':a.change.startsWith('+')?'rising':'falling'}">${a.empty?'无快照':a.change}</small></span>
 <div>${btn('swatch',inWatch(a.id)?'移出自选':'加入自选',a.id,'outline')}${btn('sprofile','查看档案',a.id,'plain','arrow')}</div></article>`).join(''):'<p class="sub hint">没有匹配的标的，试试「砚川」或「BTC」。</p>'}
 </div></section>`;
 }
 function journal(){
 const a=now(),reviews=store.reviews.filter(r=>r.asset===a.id),notes=store.notes.filter(n=>n.asset===a.id),labs=store.evidenceComparisons.filter(r=>r.asset===a.id);
 const panel=`<section class="pro-card"><h2>随手笔记</h2><p class="sub">记录自己的判断或下次要看什么。不需要调用研究员。</p>
 <label for="sidebar-note" class="sr-only">输入笔记</label><textarea id="sidebar-note" rows="3" maxlength="500" placeholder="记下你想保留的观察"></textarea><div class="preview-actions">${btn('savenote','保存本地笔记',undefined,'primary','check')}</div>
 <div class="journal-rows">${notes.map(n=>`<article><small>${E(n.time)}</small><p>${E(n.text)}</p></article>`).join('')}</div></section>`;
 return proTitle('笔记与跟踪', '研究日志','从会话保存下次核对条件，复盘时回原会话或打开对应原文。')+proContext()+`<div class="sidebar-split"><section class="pro-card"><div class="pro-row"><h2>跟踪复盘</h2><span class="pill">${reviews.filter(r=>!r.done).length} 项待核对</span></div>
 ${reviews.length?reviews.map(r=>`<article class="review-row"><span class="pill">${r.done?'已核对':'待核对'}</span><p>${E(r.text)}</p><small>${E(r.stamp)}</small>
 <div class="preview-actions">${btn('reviewtoggle',r.done?'改回待核对':'标记已核对',r.id,'outline','check')}${store.threads.some(t=>t.id===r.thread&&t.asset===r.asset)?btn('reviewthread','回原会话',r.thread,'plain','msg'):'<span class="pill">原会话已删除或不可用</span>'}${btn('cite','核对原文',0,'plain','file')}</div></article>`).join(''):'<p class="sub hint">还没有复盘。在研究员回答下点「存复盘」后同步到这里。</p>'}
 <div class="scope-card"><b>证据对照记录</b>${labs.length?labs.map(r=>`<p>${E(r.label)} · ${E(r.time)}</p>`).join(''):'<p class="sub">专业模式的「证据对照」可以保存结果。</p>'}</div></section>${panel}</div>`;
 }
 function labPage(){
 const a=now(),is=lab==='hidden';
 return proTitle('证据实验', '证据对照','把合成资料中一项关键证据遮掉，检查结论是否会改变。不是行情回测。')+proContext()+`<section class="pro-card">
 <div class="pro-row"><h2>同对象、同时间 · 是否能解释</h2>${controls('证据完整度','slab',[['full','完整资料'],['hidden','遮盖一项']],lab)}</div>
 ${a.empty?'<div class="not-ready">当前没有资料，拒绝判定。</div>':`<div class="rule-steps duo"><div><span>已知观察</span><p>${a.fact}</p>${btn('cite','原文 1',0,'plain','file')}</div><div><span>${is?'没有足够证据':'交叉核对'}</span><p>${is?(a.id==='BTC'?'遮盖现货成交量。仍能说明价格差，但不能推断现货需求。':'遮盖应收账款附注。仍能对照利润和现金流，但不能归因为回款问题。'):a.counter}</p>${is?'':btn('cite','原文 2',1,'plain','file')}</div></div>
 <p class="sub">没有原文支持时保留“不确定”，不把对照结果转成买卖建议。</p><div class="preview-actions">${btn('slabsave','存到研究日志',undefined,'primary','check')}${btn('propage','去研究员','chat','outline','msg')}</div>`}
 </section>`;
 }
 function prefs(){
 return proTitle('资料与体验偏好', '数据与设置','资料为合成样本。专业只显示更多研究工具，不是付费等级；本页偏好、笔记和样本会话保存在当前浏览器。')+`<section class="pro-card">
 <div class="pro-row pref-row"><div><h2>默认市场</h2><p class="sub">下次打开时的初始对象</p></div>${controls('启动默认市场','sprefmarket',[['stock','A 股 · 砚川'],['crypto','加密货币 · 比特币']],store.prefs.market==='crypto'?'crypto':'stock')}</div>
 <div class="pro-row pref-row"><div><h2>默认行情窗口</h2><p class="sub">切换专业行情后预选时间</p></div>${controls('启动价格窗口','sprefrange',[[0,'7 天'],[1,'30 天'],[2,'90 天']],store.prefs.range??2)}</div>
 <div class="pro-row pref-row"><div><h2>公开许可</h2><p class="sub">项目代码采用 Apache-2.0。行情及第三方内容的授权不随代码开放。</p></div><span class="pill">详见仓库根 LICENSE</span></div>
 <div class="preview-actions">${btn('local-data','本机资料',undefined,'outline','layers')}<a href="/index.html">打开留存投研</a>${btn('previewdata','浏览数据',-1,'outline','layers')}${btn('previewreport','浏览样例研报',-1,'outline','file')}</div></section>`;
 }
 function page(){
 return ({profile,watch,journal,lab:labPage,preferences:prefs}[s.page]||watch)();
 }
 function bind(){
 const q=$('#watch-search');if(q)q.oninput=e=>{filter=e.target.value;const idx=e.target.selectionStart;render();$('#watch-search')?.focus({preventScroll:true});$('#watch-search')?.setSelectionRange(idx,idx);};
 }
 function clearMobile(){if(narrow()){s.railMobile=false;document.body.classList.remove('rail-mobile-open');const t=$('#brandbar .rail-toggle');t?.setAttribute('aria-expanded','false');t?.setAttribute('aria-label','展开侧栏');}}
 function clicked(k,v){
 const a=now();
 const focus=()=>document.querySelector('[data-action="'+k+'"]'+(v!==undefined?'[data-v="'+v+'"]':''))?.focus({preventScroll:true});
 if(k==='railfold'){
 if(narrow())s.railMobile=!s.railMobile;else s.railFold=!s.railFold;
 render();if(narrow()&&s.railMobile)$('#rail .mobile-close')?.focus();else $('#brandbar .rail-toggle')?.focus();
 return true;
 }
 if(k==='railmarket'){s.railMarket=v;render();focus();return true;}
 if(k==='swatchmarket'){watchMarket=v;render();focus();return true;}
 if(k==='swatch'){
 if(inWatch(v))store.watch=store.watch.filter(id=>id!==v);else store.watch.push(v);
 persistNow();render();focus();return true;
 }
 if(k==='slab'){lab=v;render();focus();return true;}
 if(k==='slabsave'&&!a.empty){store.evidenceComparisons.unshift({asset:a.id,label:lab==='hidden'?'遮盖一项 · 不足以解释':'完整样本 · 核对待补条件',time:new Date().toLocaleString('zh-CN')});persistNow();toast('已添加到研究日志');return true;}
 if(k==='sprefmarket'||k==='sprefrange'){if(k==='sprefmarket')store.prefs.market=v;else store.prefs.range=+v;persistNow();render();focus();toast('已保存，下次打开生效');return true;}
 if(k==='savenote'){
 const q=$('#sidebar-note'),t=q?.value.trim();if(!t){q?.focus();return true;}
 store.notes.unshift({asset:a.id,text:t,time:new Date().toLocaleString('zh-CN')});persistNow();render();focus();toast('笔记已保存');return true;
 }
 if(k==='svaluation'&&a.id==='BP01'){
 const eps=$('#valuation-eps'),m=$('#valuation-mult');
 if(!eps?.checkValidity()||!m?.checkValidity()||!eps.value||!m.value){toast('请输入有效的正数与整数倍数');return true;}
 if(!store.valuation)store.valuation={};store.valuation[a.id]={eps:+eps.value,mult:+m.value};persistNow();render();focus();toast('已计算假设区间');return true;
 }
 return false;
 }
 const allowed=k=>k==='preferences'||shared.some(v=>v[0]===k)||s.tier==='desk'&&knownPro.has(k);
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&narrow()&&s.railMobile&&!$('dialog').open&&$('#preview').hidden){clearMobile();render();$('#brandbar .rail-toggle')?.focus();}});
 media.addEventListener('change',()=>{
  if(!narrow())s.railMobile=false;
  const shown=narrow()?!!s.railMobile:!s.railFold,f=$('#brandbar .rail-toggle');
  document.body.classList.toggle('rail-mobile-open',!!s.railMobile);
  f?.setAttribute('aria-expanded',String(shown));f?.setAttribute('aria-label',shown?'收起侧栏':'展开侧栏');
  if(!shown&&$('#rail')?.contains(document.activeElement))f?.focus({preventScroll:true});
 });
 return {header,page,bind,clicked,allowed,clearMobile,isShared:k=>['profile','watch','journal','lab','preferences'].includes(k)};
};