'use strict';
window.MakeResearchHistory=function({onSelect}){
 const t=window.BPDisplay.tr;
 const el=(tag,text,cls)=>{
  const n=document.createElement(tag);
  if(text!==null)n.textContent=text;
  if(cls)n.className=cls;
  return n;
 };
 const htmlId='bp-ai-history-'+(window.MakeResearchHistory.serial=(window.MakeResearchHistory.serial??0)+1);
 const makeLabel=(text,cls)=>el('p',text,cls);
 const node=el('dialog',null,'bp-ai-history');
 node.setAttribute('aria-labelledby',htmlId+'-title');
 const head=el('header',null,'bp-ai-history-head');
 const intro=el('div',null);
 const title=el('h2',t('历史研究','Research history'));title.id=htmlId+'-title';
 intro.append(title,makeLabel(t('打开历史对话继续追问，或只看已保存的复盘。','Resume a past conversation, or view only your saved reviews.'),'sub'));
 const exit=el('button',t('关闭','Close'),'outline');exit.type='button';
 head.append(intro,exit);
 const filters=el('div',null,'bp-ai-history-filter');
 const search=el('input',null);search.type='search';search.id=htmlId+'-find';search.maxLength=200;search.autofocus=true;
 search.placeholder=t('例如：比特币、600519 或研究问题','e.g. Bitcoin, 600519 or a research question');
 const label=el('label',t('筛选历史研究','Filter research history'));label.htmlFor=search.id;
 const modes=el('div',null,'bp-ai-history-modes');modes.setAttribute('role','group');
 modes.setAttribute('aria-label',t('历史类型','History type'));
 const allMode=el('button',t('全部','All')),savedMode=el('button',t('已保存复盘','Saved reviews'));
 allMode.type=savedMode.type='button';allMode.dataset.historyFilter='all';savedMode.dataset.historyFilter='saved';
 modes.append(allMode,savedMode);
 filters.append(label,search,modes);
 const status=makeLabel('', 'bp-ai-history-status sub');status.setAttribute('role','status');
 const retry=el('button',t('重新读取历史','Reload history'),'outline');retry.type='button';retry.hidden=true;
 filters.append(status,retry);
 const rows=el('ul',null,'bp-ai-history-rows');
 node.append(head,filters,rows);
 let items=[], opener=null, request=null, revision=0, view='idle', savedOnly=false;
 function syncMode(){
  allMode.setAttribute('aria-pressed',String(!savedOnly));
  savedMode.setAttribute('aria-pressed',String(savedOnly));
 }
 syncMode();
 function selectMode(next){
  if(savedOnly===next)return;
  savedOnly=next;syncMode();void load();
 }
 const valid=row=>row&&typeof row.id==='string'&&row.id.length>0&&row.id.length<=128
   &&typeof row.symbol==='string'&&/^(?:\d{6}\.(?:SH|SZ)|BTC-USDT|EDUCATION|GENERAL)$/.test(row.symbol)
   &&typeof row.question==='string'&&row.question.trim()&&typeof row.answer==='string'
   &&Array.isArray(row.evidence);
 const safely=(v,max)=>typeof v==='string'?v.trim().slice(0,max):'';
 const byName=row=>safely(row.name,80)||safely(row.instrument_name,80)||safely(row.label,80)
  ||(row.symbol==='BTC-USDT'?t('比特币','Bitcoin'):row.symbol==='EDUCATION'?t('投资知识','Investor education'):row.symbol==='GENERAL'?t('开放研究','Open research'):'');
 const normalize=value=>value.normalize('NFKC').toLocaleLowerCase().trim();
 const ordered=list=>list.map((row,i)=>[row,Date.parse(row.created_at),i])
  .sort((a,b)=>(Number.isFinite(b[1])?b[1]:0)-(Number.isFinite(a[1])?a[1]:0)||a[2]-b[2])
  .map(x=>x[0]);
 function finish(restore=true){
  ++revision;
  request?.abort();request=null;
  const previous=opener;opener=null;
  if(node.open)node.close();
  if(restore&&previous?.isConnected)previous.focus({preventScroll:true});
 }
 function draw(){
  rows.replaceChildren();retry.hidden=view!=='error';
  if(view==='loading'){status.textContent=t('正在读取本机历史…','Loading local history…');return;}
  if(view==='error'){status.textContent=t('暂时无法读取历史报告。','Saved reports are temporarily unavailable.');return;}
  const q=normalize(search.value);
  const terms=q.split(/\s+/).filter(Boolean);
  const found=items.filter(row=>{
   if(!terms.length)return true;
   const corpus=normalize([row.symbol,byName(row),safely(row.question,500),safely(row.answer,6000),safely(row.model,160),
    row.symbol==='BTC-USDT'?'比特币 bitcoin btc usdt':''].join('\n'));
   return terms.every(term=>corpus.includes(term));
  });
  const displayed=savedOnly?found:[...new Set(found.map(row=>row.conversation_id||row.id))]
   .map(id=>items.find(row=>(row.conversation_id||row.id)===id));
  status.textContent=!items.length?(savedOnly?t('还没有保存的复盘。','No reviews saved yet.'):t('还没有历史研究报告。','No research reports yet.')):
   !found.length?t('没有符合筛选条件的报告。','No reports match this search.'):
   t('显示 '+displayed.length+' 条结果',displayed.length+' result'+(displayed.length===1?'':'s'));
  const fragment=document.createDocumentFragment();
  for(const row of displayed){
   const li=el('li',null);
   const open=el('button',null,'bp-ai-history-item');open.type='button';
   const name=byName(row);
   const line=el('span',null,'bp-ai-history-item-line');
   const root=!savedOnly&&row.conversation_id?items.find(item=>item.id===row.conversation_id):null;
   line.append(el('strong',safely(root?.question||row.question,500),'bp-ai-history-question'));
   if(typeof row.review_saved_at==='string'&&Number.isFinite(Date.parse(row.review_saved_at)))line.append(el('small',t('已保存复盘','Saved review'),'bp-ai-history-badge'));
   open.append(line);
   const dt=typeof row.created_at==='string'&&Number.isFinite(Date.parse(row.created_at))
    ? safely(window.BPDisplay.time(row.created_at),100):'';
   const code=/^(?:\d{6}\.(?:SH|SZ)|BTC-USDT)$/.test(row.symbol)?row.symbol:'';
   open.append(el('small',[name,code,safely(row.model,160),dt].filter(Boolean).join(' · ')));
   open.addEventListener('click',()=>{finish(false);onSelect(row);});
   li.append(open);fragment.append(li);
  }
  rows.append(fragment);
 }
 async function load(){
  const serial=++revision;
  const wantedSaved=savedOnly;
  request?.abort();
  const controller=new AbortController();
  request=controller;items=[];view='loading';draw();
  const deadline=setTimeout(()=>controller.abort(),10000);
  try{
   const response=await fetch('/api/v1/ai-research/history'+(wantedSaved?'?saved=1':''),{
    mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal
   });
   if(!response.ok)throw Error('history');
   const data=await response.json();
   if(!Array.isArray(data?.items))throw Error('history');
   if(serial!==revision||!node.open||!node.isConnected)return;
   const seen=new Set();
   items=ordered(data.items.slice(0,300).filter(row=>{
    if(!valid(row)||seen.has(row.id))return false;
    if(wantedSaved&&(typeof row.review_saved_at!=='string'||!Number.isFinite(Date.parse(row.review_saved_at))))return false;
    seen.add(row.id);return true;
   }));
   view='ready';draw();
  }catch{
   if(serial===revision&&node.open&&node.isConnected){view='error';draw();}
  }finally{
   clearTimeout(deadline);
   if(request===controller)request=null;
  }
 }
 function open(from,preferSaved){
  if(node.open||!node.isConnected)return;
  opener=from?.focus?from:document.activeElement;
  if(typeof preferSaved==='boolean'){savedOnly=preferSaved;syncMode();}
  search.value='';node.showModal();search.focus();
  void load();
 }
 exit.addEventListener('click',()=>finish());
 search.addEventListener('input',draw);
 allMode.addEventListener('click',()=>selectMode(false));
 savedMode.addEventListener('click',()=>selectMode(true));
 retry.addEventListener('click',()=>{search.focus();void load();});
 node.addEventListener('cancel',e=>{e.preventDefault();finish();});
 node.addEventListener('keydown',e=>{
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();finish();}
 });
 return {node,open,close:finish};
};

// Saved reports are local records; opening details never invokes research.
(()=> {
 const host=document.getElementById('body'),t=window.BPDisplay.tr;
 let page=0;
 function mount(root){
  root.dataset.savedReviewMounted='true';
  const status=document.createElement('p'), rows=document.createElement('div'), nav=document.createElement('div');
  status.className='sub';status.setAttribute('role','status');nav.className='bp-pages';
  root.append(status,rows,nav);status.textContent=t('读取本地复盘…','Loading local reviews…');
  let items=[],confirmed=false, fingerprint='';
  function draw(){
   rows.replaceChildren();nav.replaceChildren();
   const last=Math.max(0,Math.ceil(items.length/6)-1);page=Math.min(page,last);
   for(const row of items.slice(page*6,page*6+6)){
    const detail=document.createElement('details'),summary=document.createElement('summary'),answer=document.createElement('p'),date=document.createElement('small');
    summary.textContent=row.question;date.textContent=window.BPDisplay.time(row.review_saved_at);
    answer.textContent=row.answer;detail.append(summary,date,answer);rows.append(detail);
   }
   if(last)for(const [offset,label] of [[-1,t('上一页','Previous')],[1,t('下一页','Next')]]){
    const b=document.createElement('button');b.type='button';b.className='outline';b.textContent=label;
    b.disabled=page+offset<0||page+offset>last;b.onclick=()=>{page+=offset;draw();};nav.append(b);
   }
   if(last){const label=document.createElement('small');label.textContent=(page+1)+' / '+(last+1);nav.prepend(label);}
  }
  window.BPLocalRead(root,async()=>{
   try{
    const r=await fetch('/api/v1/ai-research/history?saved=1',{mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000)});
    if(!r.ok)throw Error();const d=await r.json();if(!Array.isArray(d.items))throw Error();if(!root.isConnected)return;
    const next=d.items.slice(0,300).filter(row=>row&&typeof row.id==='string'&&typeof row.question==='string'&&typeof row.answer==='string'&&Number.isFinite(Date.parse(row.review_saved_at)));
    const seen=new Set();items=next.filter(row=>!seen.has(row.id)&&seen.add(row.id)).sort((a,b)=>Date.parse(b.review_saved_at)-Date.parse(a.review_saved_at));
    const key=JSON.stringify(items);if(!confirmed||key!==fingerprint){draw();fingerprint=key;}
    confirmed=true;status.textContent=items.length?t('已保存复盘：','Saved reviews: ')+items.length:t('还没有保存的复盘。','No saved reviews yet.');
   }catch{if(root.isConnected)status.textContent=confirmed?t('暂时无法刷新，保留上次记录。','Refresh unavailable; showing last confirmed records.'):t('暂时无法读取本地复盘。','Local reviews unavailable.');}
  });
 }
 const find=()=>host.querySelectorAll('[data-saved-review-list]:not([data-saved-review-mounted])').forEach(mount);
 new MutationObserver(find).observe(host,{childList:true,subtree:true});find();
})();
