'use strict';
(() => {
 const main=document.querySelector('#body');
 const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 function render(id,label,sections,initial=sections[0][0]){
  if(!sections.some(([key])=>key===initial))initial=sections[0][0];
  return '<div data-page-sections="'+id+'"><div class="bp-settings-tabs bp-page-tabs" role="tablist" aria-label="'+esc(label)+'">'+
   sections.map(([key,title])=>'<button type="button" role="tab" id="'+id+'-tab-'+key+'" data-section-tab="'+key+'" aria-selected="'+(key===initial)+'" tabindex="'+(key===initial?'0':'-1')+'" aria-controls="'+id+'-panel-'+key+'">'+esc(title)+'</button>').join('')+'</div>'+
   sections.map(([key,,content])=>'<div role="tabpanel" id="'+id+'-panel-'+key+'" data-section-panel="'+key+'" aria-labelledby="'+id+'-tab-'+key+'" tabindex="0"'+(key===initial?'':' hidden')+'>'+content+'</div>').join('')+'</div>';
 }
 function activate(group,key,focus=false){
  if(!group)return;
  const tabs=[...group.querySelectorAll(':scope > [role=tablist] > [data-section-tab]')];
  const next=tabs.find(b=>b.dataset.sectionTab===key);
  if(!next)return;
  const changed=next.getAttribute('aria-selected')!=='true';
  for(const b of tabs){b.setAttribute('aria-selected',String(b===next));b.tabIndex=b===next?0:-1;}
  for(const p of group.querySelectorAll(':scope > [data-section-panel]'))p.hidden=p.dataset.sectionPanel!==key;
  if(changed){
   if(group.getBoundingClientRect().top<main.getBoundingClientRect().top)group.scrollIntoView({block:'start'});
   group.dispatchEvent(new CustomEvent('bp:page-section',{bubbles:true,detail:{group:group.dataset.pageSections,key}}));
  }
  if(focus)next.focus({preventScroll:true});
 }
 main.addEventListener('click',e=>{const b=e.target.closest('[data-section-tab]');if(b)activate(b.closest('[data-page-sections]'),b.dataset.sectionTab,true);});
 main.addEventListener('keydown',e=>{
  const b=e.target.closest('[data-section-tab]');
  if(!b||!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
  const group=b.closest('[data-page-sections]'), tabs=[...b.parentElement.querySelectorAll('[data-section-tab]')];
  const i=e.key==='Home'?0:e.key==='End'?tabs.length-1:(tabs.indexOf(b)+(e.key==='ArrowLeft'?-1:1)+tabs.length)%tabs.length;
  e.preventDefault();activate(group,tabs[i].dataset.sectionTab,true);
 });
 function paginate(items,index,action,size=12){
  const last=Math.max(0,Math.ceil(items.length/size)-1), i=Math.min(Math.max(0,index),last);
  const t=window.BPDisplay.tr;
  const button=(offset,label,disabled)=>'<button type="button" class="outline" data-pager="'+action+'" data-index="'+(i+offset)+'"'+(disabled?' disabled':'')+'>'+esc(label)+'</button>';
  return {index:i,items:items.slice(i*size,(i+1)*size),controls:last?'<div class="bp-pages"><p role="status">'+t('第 '+(i+1)+' / '+(last+1)+' 页','Page '+(i+1)+' of '+(last+1))+'</p><div>'+button(-1,t('上一页','Previous'),i===0)+button(1,t('下一页','Next'),i===last)+'</div></div>':''};
 }
 function pagerFocus(action,start){
  const selector='[data-pager="'+action+'"]:not(:disabled)';
  (document.querySelector(selector+'[data-index="'+start+'"]')||document.querySelector(selector))?.focus({preventScroll:true});
 }
 window.BPPageSections=Object.freeze({render,activate,paginate,pagerFocus});
})();

// Local status reads only: one timer per visible mount, never a producer.
window.BPLocalRead=function(root,read,interval=20000){
 let timer=null, running=false, stopped=false;
 const visible=()=>root.isConnected&&!document.hidden&&!root.closest('[hidden]');
 function stop(){stopped=true;clearTimeout(timer);observer.disconnect();document.removeEventListener('visibilitychange',wake);}
 function schedule(ms=typeof interval==='function'?interval():interval){
  clearTimeout(timer);if(stopped||!visible())return;
  timer=setTimeout(tick,ms);
 }
 async function tick(){if(!root.isConnected){stop();return;}if(!visible()||running)return;
  running=true;try{await read();}finally{running=false;schedule();}
 }
 function wake(){clearTimeout(timer);if(!root.isConnected){stop();return;}if(visible())schedule(0);}
 let wasVisible=visible();
 const observer=new MutationObserver(()=>{if(!root.isConnected){stop();return;}const next=visible();if(next!==wasVisible){wasVisible=next;wake();}});
 observer.observe(document.getElementById('body'),{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']});
 document.addEventListener('visibilitychange',wake);wake();
 return {schedule,stop};
};
