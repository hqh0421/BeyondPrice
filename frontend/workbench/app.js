(()=>{'use strict';
const $=s=>document.querySelector(s);
const body=$('#body');
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={usage:[window.BPDisplay.tr('运营与用量','Usage & operations'),'clock'],chat:[window.BPDisplay.copy('AI 投研'),'msg'],profile:[window.BPDisplay.copy('标的档案'),'layers'],watch:[window.BPDisplay.copy('观察清单'),'check'],journal:[window.BPDisplay.tr('日志管理','Research records'),'note'],market:[window.BPDisplay.copy('行情'),'up'],lab:[window.BPDisplay.copy('证据对照'),'layers'],backtest:[window.BPDisplay.copy('回测'),'clock'],strategy:[window.BPDisplay.copy('策略'),'file'],portfolio:[window.BPDisplay.copy('资产总览'),'layers'],connections:[window.BPDisplay.copy('账户连接'),'external'],preferences:[window.BPDisplay.copy('数据与设置'),'note']};
const glyph={msg:'M4 4h16v13H9l-5 4V4Zm4 5h8m-8 4h6',layers:'m3 8 9-5 9 5-9 5-9-5Zm0 4 9 5 9-5m-18 4 9 5 9-5',check:'m5 12 4 4 10-10',note:'M6 3h12v18H6Zm3 5h6m-6 4h6m-6 4h4',up:'m3 18 6-7 4 3 7-9m-5 0h5v5',clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',file:'M6 3h8l4 4v14H6Zm8 0v5h4m-9 4h6m-6 4h6',external:'M13 5h6v6m0-6-9 9m1-7H5v12h12v-6',rail:'M3 4h18v16H3zM9 4v16',close:'m6 6 12 12M6 18 18 6',history:'M3 11a9 9 0 1 1 2.6 7.3M3 4v7h7m2-4v5l3 2',plus:'M12 5v14M5 12h14'};
const icon=(n,w=17)=>'<svg viewBox="0 0 24 24" width="'+w+'" height="'+w+'" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none" aria-hidden="true"><path d="'+glyph[n]+'"/></svg>';
const workspace=window.BPWorkspace;
const prefs=workspace.get('layout'), notes=workspace.get('notes');
const pro=['lab','backtest','strategy'];
let page=['#display-preferences','#model-settings'].includes(location.hash)?'preferences':'chat', tier=prefs.tier==='desk'?'desk':'learn', fold=false, mobile=false;
let activePrefs=location.hash==='#model-settings'?'models':'display', noteIndex=0;
const mq=matchMedia('(max-width: 730px)');
const t=window.BPDisplay.tr;
const menu=(k,short=false)=>{
 const label=k==='portfolio'?t('资产与账户','Assets & accounts'):k==='watch'?t('自选','Watchlist'):paths[k][0];
 const current=page===k||k==='portfolio'&&page==='connections'||k==='watch'&&page==='profile';
 return '<button type="button" class="rail-item'+(short?' rail-utility':'')+'" data-page="'+k+'" title="'+label+'" aria-label="'+label+'" '+(current?'aria-current="page"':'')+'>'+icon(paths[k][1])+(!short?'<span>'+label+'</span>':'')+(k==='watch'?'<small data-watch-count class="rail-count" aria-hidden="true"></small>':'')+'</button>';
};
const navGroup=(title,keys)=>'<section class="rail-group"><div class="rail-caption">'+title+'</div>'+keys.map(k=>menu(k)+(k==='chat'?'<a class="rail-item" href="/workbench/research-studio.html" title="'+t('深度研报','Research studio')+'" aria-label="'+t('深度研报','Research studio')+'">'+icon('file')+'<span>'+t('深度研报','Research studio')+'</span></a>':'')).join('')+'</section>';
const heading=(k,line)=>window.BPDisplay.copy('<header class="pro-title"><p class="eyebrow">价格之外</p><h1 id="page-title">')+paths[k][0]+'</h1><p class="sub">'+line+'</p></header>';
function syncLayoutControls(){
 for(const b of document.querySelectorAll('[data-tier-settings] [data-tier]'))b.setAttribute('aria-pressed',String(b.dataset.tier===tier));
}
function rail(){
 document.body.classList.toggle('rail-fold',fold);document.body.classList.toggle('rail-mobile-open',mobile);
 const isShown=mq.matches?mobile:!fold;
 $('#rail').innerHTML=window.BPDisplay.copy('<div class="rail-brand"><img src="/workbench/brand/mark-mono.svg" alt="" width="36" height="36"><span>价格之外<small>BeyondPrice</small></span><button type="button" class="square mobile-close" data-fold aria-label="收起侧栏">')+icon('close')+window.BPDisplay.copy('</button></div><nav class="rail-nav" aria-label="工作台">')+
  navGroup(t('盯盘','Markets'),['market','watch'])+navGroup(t('研究','Research'),['chat','journal'])+(tier==='desk'?navGroup(t('专业工具','Professional tools'),pro):'')+
  '</nav><div class="rail-foot">'+menu('portfolio')+'<div class="rail-system">'+menu('preferences')+menu('usage',true)+'</div>'+window.BPDisplay.copy('<p>官方行情 · 只读</p></div>');
 const researchButtons=page==='chat'?'<div class="bp-research-bar" role="group" aria-label="'+t('投研会话操作','Research conversation controls')+'">'+
  '<button type="button" data-research-header="history" aria-haspopup="dialog" aria-label="'+t('历史对话','History')+'" title="'+t('历史对话','History')+'">'+icon('history',16)+'<span>'+t('历史对话','History')+'</span></button>'+
  '<button type="button" data-research-header="new" aria-label="'+t('新建对话','New chat')+'" title="'+t('新建对话','New chat')+'">'+icon('plus',16)+'<span>'+t('新建对话','New chat')+'</span></button></div>':'';
 $('#brandbar').classList.toggle('bp-has-research-bar',page==='chat');
 $('#brandbar').innerHTML='<div class="trail"><button type="button" data-fold class="square rail-toggle" aria-label="'+(isShown?window.BPDisplay.copy('收起侧栏'):window.BPDisplay.copy('展开侧栏'))+'" aria-expanded="'+isShown+'" aria-controls="rail">'+icon('rail')+window.BPDisplay.copy('</button><span>价格之外</span><strong>')+paths[page][0]+window.BPDisplay.copy('</strong></div><div class="bar-right">'+researchButtons+'<span class="sub bp-workspace-sync" data-workspace-status aria-live="polite"></span><span class="pill live-clue"><i></i>官方数据 · 只读</span></div>');
 live.rail();paintWorkspaceStatus();syncLayoutControls();
}
function paintWorkspaceStatus(){
 const node=$('[data-workspace-status]');if(!node)return;
 node.textContent=({offline:t('浏览器暂存','Browser copy'),saving:t('正在保存…','Saving…'),conflict:t('有待处理的浏览器修改','Unsynced changes need review'),rejected:t('本机未保存','Not saved locally')})[workspace.status()]||'';
}
document.addEventListener('bp:workspace-status',paintWorkspaceStatus);
const info={
 lab:[window.BPDisplay.copy('暂未接入真实公告及财报原文。'),window.BPDisplay.copy('核对证据需要原始文件、披露时间和可定位的出处。')],
 backtest:[window.BPDisplay.copy('暂无可用的回测运行数据。'),window.BPDisplay.copy('真实行情图不等于回测；完整历史覆盖、交易规则和成本未验证之前，不生成收益或绩效。')],
 strategy:[window.BPDisplay.copy('暂无已发布的研究策略。'),window.BPDisplay.copy('策略执行未启用。这个工作台不会下单、撤单或划转。')],

};
function journal(){
 const slice=window.BPPageSections.paginate(notes,noteIndex,'notes',6);noteIndex=slice.index;
 return heading('journal',t('回看本机记录和已保存的复盘。新复盘从 AI 投研的回答中保存。','Review local notes and saved reviews. Save new reviews from an AI research response.'))+
 '<section class="pro-card"><h2>'+t('投研复盘','Research reviews')+'</h2><button type="button" class="outline" data-open-saved-reviews>'+t('查看已保存复盘','Open saved reviews')+'</button><div data-saved-review-list class="journal-rows"></div></section>'+
 '<section class="pro-card"><h2>'+t('本机笔记','Local notes')+'</h2><div class="journal-rows">'+(notes.length?slice.items.map(n=>'<article><small>'+esc(window.BPDisplay.time(n.time))+'</small><p>'+esc(n.text)+'</p></article>').join(''):'<p class="sub">'+t('没有旧笔记。','No earlier notes.')+'</p>')+'</div>'+slice.controls+'</section>';
}
function layoutSettings(){
 const option=(key,title,detail)=>'<button type="button" class="bp-layout-option" data-tier="'+key+'"><span class="bp-layout-dot" aria-hidden="true"></span><span><strong>'+title+'</strong><small>'+detail+'</small></span></button>';
 return '<section class="bp-pref-panel bp-layout-panel" data-tier-settings aria-labelledby="bp-layout-title"><div class="bp-pref-heading"><div><h2 id="bp-layout-title">'+t('工作台布局','Workspace layout')+'</h2><p>'+t('只改变可见工具，不影响数据或已保存偏好。','Changes which tools are shown, without changing data or saved preferences.')+'</p></div></div><div class="bp-layout-options" role="group" aria-labelledby="bp-layout-title">'+
  option('learn',t('入门','Beginner'),t('行情、自选、AI 投研','Markets, watchlist and AI research'))+
  option('desk',t('专业','Pro'),t('另含证据对照、回测和策略','Adds evidence comparison, backtests and strategies'))+'</div></section>';
}
const prefsSections={
 display:[t('显示与图表','Display & charts'),'<div class="bp-live-pref">'+layoutSettings()+'<section class="bp-pref-panel" data-display-settings></section></div>'],
 sources:[window.BPDisplay.tr('行情来源','Data sources'),'<section data-live-settings></section>'],
 models:[window.BPDisplay.tr('模型配置','Models'),'<section data-model-settings></section>'],
 notifications:[t("消息提醒","Notifications"),'<section data-notification-settings></section>'],
 marketAlerts:[t("行情提醒","Market alerts"),'<section data-market-alert-settings></section>'],
 backup:[t('工作区备份','Workspace backup'),'<div class="bp-live-pref"><section class="bp-pref-panel bp-workspace-tools" data-workspace-settings></section></div>']
};
function selectPrefs(key, focus=false){
 const wrap=$('.bp-settings-tabs'),pane=$('#bp-settings-panel');if(!wrap||!pane||!Object.hasOwn(prefsSections,key))return;
 activePrefs=key;
 for(const b of wrap.querySelectorAll('[role=tab]')){
  const selected=b.dataset.settingsTab===key;
  b.setAttribute('aria-selected',String(selected));b.tabIndex=selected?0:-1;
  if(selected&&focus)b.focus({preventScroll:true});
 }
 if(pane.dataset.panel===key)return;
 pane.dataset.panel=key;
 pane.setAttribute('aria-labelledby','bp-settings-tab-'+key);
 pane.innerHTML=prefsSections[key][1];
 body.scrollTop=0;
 syncLayoutControls();
}
function drawPrefs(){
 const t=window.BPDisplay.tr;
 const tabs=Object.entries(prefsSections).map(([k,[label]])=>'<button type="button" id="bp-settings-tab-'+k+'" data-settings-tab="'+k+'" aria-controls="bp-settings-panel" role="tab">'+label+'</button>').join('');
 body.innerHTML=heading('preferences',t('按类别管理日常配置。运营数据在「运营与用量」中查看。','Manage preferences by category. Operational data is separate in Usage & operations.'))+
 '<div class="bp-settings-shell"><div role="tablist" class="bp-settings-tabs" aria-label="'+t('设置分类','Settings categories')+'">'+tabs+'</div><div id="bp-settings-panel" role="tabpanel" tabindex="0"></div></div>';
 selectPrefs(activePrefs);
}

function render(){
 rail();
 if(live.draw())return;
 if(page==='connections'){connections.draw();return;}
 if(page==='portfolio'){connections.drawPortfolio();return;}
 if(page==='preferences'){drawPrefs();return;}
 if(page==='usage'){
  body.innerHTML=heading(page,window.BPDisplay.tr('查看本机使用情况。这里只展示统计，不更改配置。','Review local usage. This view never changes settings.'))+'<section data-model-usage-panel></section>';return;
 }
 if(page==='journal'){body.innerHTML=journal();return;}
 if(page==='strategy'&&window.MakeFactorPool){
  body.innerHTML=heading(page,window.BPDisplay.tr('内置模板、单因子验证与多因子组合池（仅研究，不自动下单）。','Factor templates, single-factor validation and composite factor pool (research only).'));
  const mount=document.createElement('section');body.append(mount);
  window.MakeFactorPool.mount(mount);return;
 }
 const [status,detail]=info[page];
 body.innerHTML=heading(page,status)+'<section class="pro-card not-ready"><h2>'+status+'</h2><p class="sub">'+detail+'</p>'+'</section>';
}
function go(k){if(!Object.hasOwn(paths,k)||pro.includes(k)&&tier!=='desk')return;page=k;mobile=false;render();body.scrollTop=0;body.focus({preventScroll:true});}
const connections=window.MakeResearchConnections({body});
const live=window.MakeInlineMarket({body,page:()=>page,rerender:render,navigate:go});
document.addEventListener('click',e=>{
 const button=e.target.closest('button');if(!button)return;
 if(button.matches('#brandbar [data-research-header]')&&page==='chat'){live.researchAction(button.dataset.researchHeader,button);return;}
 if(button.hasAttribute('data-fold')){
  if(mq.matches)mobile=!mobile;else fold=!fold;
  rail();(mobile&&mq.matches?$('#rail .mobile-close'):$('#brandbar .rail-toggle'))?.focus();return;
 }
 if(button.matches('[data-tier-settings] [data-tier]')){
  const next=button.dataset.tier==='desk'?'desk':'learn';
  if(!workspace.save('layout',{tier:next}))return;tier=next;
  rail();button.focus({preventScroll:true});return;
 }
 if(button.dataset.settingsTab&&page==='preferences'){selectPrefs(button.dataset.settingsTab,true);return;}
 if(button.hasAttribute('data-open-saved-reviews')&&page==='journal'){go('chat');document.dispatchEvent(new Event('bp:research-open-saved-reviews'));return;}
 if(button.dataset.pager==='notes'&&page==='journal'){
  const old=noteIndex;
  noteIndex=Number(button.dataset.index);body.innerHTML=journal();
  window.BPPageSections.pagerFocus('notes',noteIndex+(noteIndex-old));return;
 }
 if(button.dataset.page)go(button.dataset.page);
});
body.addEventListener('keydown',e=>{
 const b=e.target.closest('.bp-settings-tabs [role=tab][data-settings-tab]');
 if(!b||!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
 e.preventDefault();const all=Object.keys(prefsSections),i=all.indexOf(b.dataset.settingsTab);
 const next=e.key==='Home'?0:e.key==='End'?all.length-1:(i+(e.key==='ArrowLeft'?-1:1)+all.length)%all.length;
 selectPrefs(all[next],true);
});
mq.addEventListener('change',()=>{mobile=false;rail();});
render();
})();
