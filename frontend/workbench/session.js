
'use strict';
// Sessions drawer: scoped to the active research asset, no network or model dependency.
window.MakeSessionManager=function(ctx){
 const {$,E,icon,btn,now,idOf,store,s,dialogUI,dialog,persist,openThread,deleteThread,hasDraft,render,toast,closePreview}=ctx;
 let opened=false,filter='active',search='',op=null,runId=null;
 const normalize=t=>String(t??'').trim().toLocaleLowerCase('zh-CN');
 const scoped=id=>store.threads.find(t=>t.id===id&&t.asset===now().id);
 const all=()=>store.threads.filter(t=>t.asset===now().id);
 const busy=t=>s.jobs?.thread===t.id;
 const waiting=t=>hasDraft(t.asset,t.id);
 const deleteBlock=t=>busy(t)?'本轮仍在运行；请先停止或等它结束。':waiting(t)?'会话有未发送的草稿或引用；先处理草稿，或改用归档。':'';
 const isOpen=()=>opened&&dialog.open&&dialog.classList.contains('session-drawer');
 const safeSel=id=>CSS.escape(id);
 const pinSort=(a,b)=>filter==='active'?Number(!!b.pinned)-Number(!!a.pinned):0;
 const dateSort=(a,b)=>(b.updatedAt||b.createdAt||0)-(a.updatedAt||a.createdAt||0);
 const stamp=t=>{
 const n=Number(t.updatedAt||t.createdAt);
 return n>0&&Number.isFinite(n)?new Date(n).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):t.seed?'样例会话':'本机会话';
 };
 function opener(){
 return `<button type="button" class="plain session-trigger" data-action="sessionmanager" aria-haspopup="dialog" aria-controls="dialog" aria-expanded="${isOpen()}">${icon('msg',16)}<span>会话管理</span></button>`;
 }
 function tabs(){
 const list=all(), archived=list.filter(t=>t.archived).length;
 return [['active','活跃',list.length-archived],['archive','已归档',archived]].map(([k,label,n])=>`<button type="button" data-action="sessionfilter" data-v="${k}" aria-pressed="${filter===k}">${label} <small>${n}</small></button>`).join('');
 }
 const findToggle=id=>$('.session-entry[data-thread="'+safeSel(id)+'"] [data-action=sessionmenu]');
 const focusRow=(id)=>findToggle(id)?.focus({preventScroll:true});
 function actionMarkup(t){
 if(!op||op.id!==t.id)return '';
 if(op.mode==='rename'){
 return `<form class="session-op" id="session-rename-form" autocomplete="off"><label for="session-title-input">会话名称</label><div class="session-rename"><input id="session-title-input" maxlength="60" required value="${E(t.title||'新会话')}"><div>${btn('sessioncancel','取消',t.id,'plain')}<button type="submit" class="primary">保存</button></div></div><p class="session-error" id="session-rename-error" role="status"></p></form>`;
 }
 if(op.mode==='remove'){
 const blocked=deleteBlock(t);
 return `<div class="session-op confirm" role="group" aria-label="确认删除"><strong>删除这条会话？</strong>
 <p>会话正文会从本机移除，无法恢复。已保存的复盘会保留，但无法再跳到原会话。</p>
 ${blocked?'<p class="session-block">'+E(blocked)+'</p>':''}
 <div class="session-operation-row">${btn('sessioncancel','取消',t.id,'outline')}<button data-action="sessiondeleteconfirm" data-v="${E(t.id)}" ${blocked?'disabled':''} class="primary">确认删除</button></div></div>`;
 }
 const blocked=deleteBlock(t);
 return `<div class="session-op compact-actions" aria-label="会话操作">
 ${!t.archived?btn('sessionpin',t.pinned?'取消置顶':'置顶',t.id,'outline'):''}
 ${btn('sessionrename','重命名',t.id,'outline')}
 <button type="button" data-action="sessionarchive" data-v="${E(t.id)}" class="outline" ${busy(t)?'disabled title="运行中无法更改归档状态"':''}>${t.archived?'恢复':'归档'}</button>
 <button type="button" data-action="sessiondelete" data-v="${E(t.id)}" class="outline" ${blocked?'disabled title="'+E(blocked)+'"':''}>删除</button>
 ${blocked?'<small class="session-block">'+E(blocked)+'</small>':''}</div>`;
 }
 function rows(){
 const wanted=filter==='archive', q=normalize(search), list=all().filter(t=>!!t.archived===wanted&&(!q||normalize(t.title||'新会话').includes(q))).sort((a,b)=>pinSort(a,b)||dateSort(a,b));
 const section=$('#session-list');if(!section)return;
 section.innerHTML=list.length?list.map(t=>`<article class="session-entry ${idOf()===t.id?'here':''}" data-thread="${E(t.id)}">
 <div class="session-entry-row"><button type="button" class="session-select" data-action="sessionopen" data-v="${E(t.id)}" ${idOf()===t.id?'aria-current="true"':''}>
 <span class="session-bullet">${icon('msg',15)}</span><span class="session-text"><strong>${E(t.title||'新会话')}</strong><small>${stamp(t)} · ${t.log.length} 条消息</small></span>
 <span class="session-row-tags">${idOf()===t.id?'<small>当前</small>':''}${t.pinned&&!t.archived?'<small>置顶</small>':''}${busy(t)?'<small>运行中</small>':waiting(t)?'<small>有草稿</small>':''}</span></button>
 <button type="button" class="session-menu square" data-action="sessionmenu" data-v="${E(t.id)}" aria-label="会话操作：${E(t.title||'新会话')}" aria-expanded="${op?.id===t.id}"><span aria-hidden="true">⋯</span></button></div>
 ${actionMarkup(t)}</article>`).join(''):
 `<div class="session-empty">${icon(q?'layers':wanted?'note':'msg',21)}<strong>${q?'没有匹配的会话':wanted?'还没有已归档的会话':'没有活跃会话'}</strong><p>${q?'试试会话名称中的其他词。':wanted?'归档的会话以后可以在这里恢复。':'可在投研页点击新对话开始。'}</p></div>`;
 const count=$('#session-count');if(count)count.textContent=list.length+' 条会话';
 const form=$('#session-rename-form');if(form)form.onsubmit=e=>{e.preventDefault();rename();};
 }
 function repaint(){
 const seg=$('#session-tabs');if(seg)seg.innerHTML=tabs();rows();
 }
 function open(){
 closePreview();
 opened=true;filter='active';search='';op=null;runId=s.jobs?.thread||null;
 const a=now();
 dialogUI('会话管理',`<div class="session-scope"><strong>${a.name}</strong><span>${a.market} · ${a.code}</span><span class="pill">仅当前标的</span></div>
 <label class="session-search" for="session-query">${icon('search',17)}<input id="session-query" type="search" aria-label="搜索会话名称" maxlength="80" autofocus placeholder="搜索会话名称" autocomplete="off"></label>
 <div class="session-filterbar"><div id="session-tabs" class="session-tabs" role="group" aria-label="会话状态">${tabs()}</div><span id="session-count" role="status"></span></div>
 <div id="session-list" class="session-list-mgmt" aria-label="会话列表"></div>
 <div class="session-foot">归档可恢复。会话及复盘只存本机。</div>`,'drawer session-drawer');
 const q=$('#session-query');q.oninput=()=>{search=q.value;op=null;rows();};
 rows();
 $('[data-action=sessionmanager]')?.setAttribute('aria-expanded','true');
 }
 function close(){
 if(!opened||dialog.open)return false;
 opened=false;op=null;
 if(!dialog.classList.contains('session-drawer'))return false;
 const trigger=$('[data-action=sessionmanager]');
 trigger?.setAttribute('aria-expanded','false');
 const f=document.activeElement;
 if(!f||f===document.body||f===document.documentElement||!f.isConnected||dialog.contains(f))trigger?.focus({preventScroll:true});
 return true;
 }
 function escape(e){
 if(e.key!=='Escape'||!isOpen())return;
 e.preventDefault();e.stopPropagation();
 if(op){const id=op.id;if(op.mode==='menu')op=null;else op.mode='menu';rows();focusRow(id);}
 else dialog.close();
 }
 function changed(){
 if(!isOpen())return;
 if(runId===(s.jobs?.thread||null))return;
 runId=s.jobs?.thread||null;
 // A background completion can update a row without replacing a live rename/confirmation field.
 if(op&&op.mode!=='menu')return;
 const focused=document.activeElement?.dataset;
 rows();if(focused?.action?.startsWith('session')&&focused.v){const next=$('#session-list [data-action="'+safeSel(focused.action)+'"][data-v="'+safeSel(focused.v)+'"]');if(next&&!next.disabled)next.focus({preventScroll:true});}
 }
 function rename(){
 if(!op||op.mode!=='rename')return;
 const t=scoped(op.id), input=$('#session-title-input'), v=input?.value.trim();
 if(!t||!input)return;
 if(!v){$('#session-rename-error').textContent='名称不能为空。';input.focus();return;}
 t.title=v.slice(0,60);persist();const id=t.id;op=null;repaint();
 if(findToggle(id))focusRow(id);else $('#session-query')?.focus();
 toast('会话名称已更新');
 }
 function handler(k,v){
 if(k==='sessionmanager'){open();return true;}
 if(!k.startsWith('session')||k==='session')return false;
 if(!isOpen())return true;
 if(k==='sessionfilter'){
 filter=v==='archive'?'archive':'active';op=null;repaint();$('[data-action=sessionfilter][data-v="'+filter+'"]')?.focus();return true;
 }
 const t=scoped(v);if(!t)return true;
 if(k==='sessionopen'){openThread(t);return true;}
 if(k==='sessionmenu'){
 const already=op?.id===t.id;op=already?null:{id:t.id,mode:'menu'};rows();focusRow(t.id);return true;
 }
 if(k==='sessionpin'&&!t.archived){t.pinned=!t.pinned;persist();op=null;repaint();focusRow(t.id);toast(t.pinned?'已置顶':'已取消置顶');return true;}
 if(k==='sessionrename'){
 op={id:t.id,mode:'rename'};rows();$('#session-title-input')?.select();$('#session-title-input')?.focus({preventScroll:true});return true;
 }
 if(k==='sessioncancel'){op={id:t.id,mode:'menu'};rows();focusRow(t.id);return true;}
 if(k==='sessionarchive'){
 if(busy(t)){toast('会话运行中，暂不能归档。');return true;}
 t.archived=!t.archived;persist();op=null;render();repaint();$('#session-query')?.focus({preventScroll:true});toast(t.archived?'已归档，可随时恢复':'会话已恢复');return true;
 }
 if(k==='sessiondelete'){
 if(deleteBlock(t)){toast(deleteBlock(t));return true;}
 op={id:t.id,mode:'remove'};rows();$('.session-op.confirm [data-action=sessioncancel]')?.focus({preventScroll:true});return true;
 }
 if(k==='sessiondeleteconfirm'){
 if(!op||op.mode!=='remove'||op.id!==t.id)return true;
 if(deleteBlock(t)){rows();toast(deleteBlock(t));return true;}
 const saved=deleteThread(t);
 op=null;repaint();$('#session-query')?.focus({preventScroll:true});toast(saved?'会话已从本机删除':'本页已移除，但浏览器没有保存本次删除');return true;
 }
 return true;
 }
 dialog.addEventListener('keydown',escape);
 return {opener,handler,close,changed,isOpen};
};
