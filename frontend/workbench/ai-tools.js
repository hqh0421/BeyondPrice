'use strict';
window.MakeResearchTools=function({question}={}){
 const t=window.BPDisplay.tr, endpoint='/api/v1/ai-attachments', maxBytes=2*1024*1024;
 const formats={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp',txt:'text/plain',md:'text/markdown',csv:'text/csv',pdf:'application/pdf'};
 const files=new Map(), contexts=new Map();let pending=0, queue=Promise.resolve(), notice='';
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n;};
 const node=el('div',null,'bp-ai-tools'),tray=el('div',null,'bp-ai-tools-tray');
 const live=el('p',null,'bp-ai-tools-status');live.setAttribute('role','status');live.setAttribute('aria-live','polite');
 const chips=el('ul',null,'bp-ai-tools-chips');chips.setAttribute('aria-label',t('本机草稿附件和引用','Local draft attachments and references'));
 tray.append(chips,live);tray.hidden=true;
 const svg=(paths)=>{const g=document.createElementNS('http://www.w3.org/2000/svg','svg');g.setAttribute('viewBox','0 0 24 24');g.setAttribute('width','17');g.setAttribute('height','17');g.setAttribute('fill','none');g.setAttribute('stroke','currentColor');g.setAttribute('stroke-width','1.7');g.setAttribute('stroke-linecap','round');g.setAttribute('stroke-linejoin','round');g.setAttribute('aria-hidden','true');for(const d of paths){const p=document.createElementNS(g.namespaceURI,'path');p.setAttribute('d',d);g.append(p);}return g;};
 function button(label,paths){
  const n=el('button',null,'bp-ai-tool');n.type='button';n.title=label;n.setAttribute('aria-label',label);n.append(svg(paths));return n;
 }
 const attach=button(t('添加附件，也可复制粘贴或拖入输入框','Add attachments, or paste or drop files into the composer'),['M20 10.5l-8.8 8.8a5 5 0 0 1-7.1-7.1L14.4 2a3.5 3.5 0 0 1 5 5L9.1 17.2a2 2 0 0 1-2.8-2.8l8.4-8.4']);
 const at=button(t('选择 MCP 或 Skill 引用','Choose an MCP or Skill reference'),['M16 8v5a2 2 0 0 0 4 0v-1a8 8 0 1 0-4.4 7.2M16 12a4 4 0 1 0-8 0 4 4 0 0 0 8 0z']);
 const voice=button(t('语音输入 · 尚未开放','Voice input · not yet available'),['M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-3 0h6']);
 const picker=el('input');picker.type='file';picker.accept='.png,.jpg,.jpeg,.webp,.txt,.md,.csv,.pdf';picker.multiple=true;picker.hidden=true;
 const popup=el('div',null,'bp-ai-tools-popup');popup.hidden=true;popup.setAttribute('role','group');popup.setAttribute('aria-label',t('MCP 和 Skill 草稿引用','MCP and Skill draft references'));at.setAttribute('aria-expanded','false');
 node.append(attach,picker,at,voice,popup);
 function say(s){notice=s;live.textContent=s;tray.hidden=!files.size&&!contexts.size&&!pending&&!s;}
 function redraw(){
  chips.replaceChildren();
  const add=(entry,onRemove)=>{
   const li=el('li',null,'bp-ai-tool-chip'), label=el('span',entry.label),x=el('button','×');
   label.title=entry.label;
   x.type='button';x.setAttribute('aria-label',t('移除 ','Remove ')+entry.label);
   x.addEventListener('click',onRemove);li.append(label,x);chips.append(li);
  };
  for(const f of files.values())add({label:f.name},()=>void discard(f));
  for(const c of contexts.values())add({label:'@ '+c.label},()=>{contexts.delete(c.id);redraw();say(t('已移除本机引用。','Local reference removed.'));});
  tray.hidden=!files.size&&!contexts.size&&!pending&&!notice;
  attach.disabled=files.size+pending>=3;
 }
 async function rpc(data){
  const r=await fetch(endpoint,{method:'POST',mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),signal:AbortSignal.timeout(15000)});
  if(!r.ok)throw Error(String(r.status));
  return r.json();
 }
 async function discard(f){
  if(f.discarding)return;
  f.discarding=true;
  try{
   if((await rpc({action:'discard',id:f.id})).ok!==true)throw Error();
   files.delete(f.id);redraw();say(t('已删除临时附件。','Temporary attachment removed.'));
  }catch{say(t('未能确认删除，请再试一次。','Could not confirm removal. Try again.'));}
  finally{f.discarding=false;}
 }
 function b64(buf){
  let out='';const bytes=new Uint8Array(buf);
  for(let i=0;i<bytes.length;i+=8192)out+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(out);
 }
 function enqueue(batch){
  const available=3-files.size-pending, chosen=[];
  let skipped=false;
  for(const file of batch){
   const mime=formats[file.name.split('.').at(-1)?.toLowerCase()];
   if(!mime||file.size<1||file.size>maxBytes||chosen.length>=available){skipped=true;continue;}
   chosen.push({file,mime});
  }
  if(!chosen.length){say(t('最多 3 个附件，每个不超过 2 MiB。支持 PNG、JPG、WebP、TXT、MD、CSV、PDF。','Up to 3 files, 2 MiB each. PNG, JPG, WebP, TXT, MD, CSV and PDF only.'));return;}
  pending+=chosen.length;redraw();say(t('正在暂存到本机…','Staging locally…'));
  queue=queue.then(async()=>{
   let failure=false;
   for(const {file,mime} of chosen){
    try{
     const r=await rpc({action:'upload',name:file.name,mime,data:b64(await file.arrayBuffer())});
     if(typeof r?.id!=='string'||!r.id||typeof r.name!=='string'||r.mime!==mime||r.size!==file.size)throw Error();
     files.set(r.id,r);
    }catch{failure=true;}
    finally{pending--;redraw();}
   }
   if(failure||skipped)say(t('部分文件未保存。检查格式与大小；已暂存的文件不会发送给模型。','Some files could not be saved. Check type and size. Staged files are not sent to the model.'));
   else say(t('附件已暂存于本机，仅用于当前草稿，不会发送给模型。','Attachments are local to this draft and are not sent to the model.'));
  });
 }
 attach.addEventListener('click',()=>picker.click());
 picker.addEventListener('change',()=>{if(picker.files?.length)enqueue([...picker.files]);picker.value='';});
 function transferred(transfer){
  const listed=Array.from(transfer?.files??[]);
  return listed.length?listed:Array.from(transfer?.items??[]).filter(i=>i.kind==='file').map(i=>i.getAsFile()).filter(Boolean);
 }
 question?.addEventListener('paste',e=>{
  const incoming=transferred(e.clipboardData);
  if(!incoming.length)return; // Preserve native text paste; never resolve clipboard paths as files.
  e.preventDefault();
  const ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'};
  enqueue(incoming.map((file,i)=>file.name?.includes('.')||!ext[file.type]?file:
   new File([file],'pasted-image-'+(i+1)+'.'+ext[file.type],{type:file.type})));
 });
 function bindDropTarget(entry){
  let depth=0;
  const isFileDrag=e=>Array.from(e.dataTransfer?.types??[]).includes('Files');
  const clear=()=>{depth=0;entry.classList.remove('bp-chat-file-drag');};
  entry.dataset.fileDropLabel=t('松开添加本机附件','Drop to add local attachments');
  entry.addEventListener('dragenter',e=>{if(!isFileDrag(e))return;e.preventDefault();depth++;entry.classList.add('bp-chat-file-drag');});
  entry.addEventListener('dragover',e=>{if(!isFileDrag(e))return;e.preventDefault();e.dataTransfer.dropEffect='copy';});
  entry.addEventListener('dragleave',()=>{if(depth>0&&!--depth)clear();});
  entry.addEventListener('dragend',clear);
  entry.addEventListener('drop',e=>{
   const incoming=transferred(e.dataTransfer);
   if(!isFileDrag(e)&&!incoming.length){clear();return;}
   e.preventDefault();e.stopPropagation();clear();
   if(incoming.length)enqueue(incoming);
  });
 }
 const options=[
  ['MCP','public-evidence',t('公开行情证据','Public market evidence'),t('投研已使用公开数据；@ 引用不会调用 MCP','Research already uses public data; @ does not call MCP')],
  ['Skill','research-outline',t('投研提纲','Research outline'),t('仅草稿引用 · 执行待接入','Draft reference only · execution not connected')],
  ['Skill','evidence-review',t('证据核对','Evidence review'),t('仅草稿引用 · 执行待接入','Draft reference only · execution not connected')]
 ];
 function toggle(open,focus=true){
  popup.hidden=!open;at.setAttribute('aria-expanded',String(open));
  if(open&&focus)popup.querySelector('button')?.focus();
  if(!open&&focus)at.focus();
 }
 popup.append(el('p',t('@ 本机草稿引用','@ Local draft references'),'bp-ai-tools-popup-title'));
 let group='';
 for(const [category,id,label,note] of options){
  if(category!==group){group=category;popup.append(el('p',group,'bp-ai-tools-group'));}
  const pick=el('button',null,'bp-ai-tools-option');pick.type='button';pick.append(el('strong',label),el('small',note));popup.append(pick);
  pick.addEventListener('click',()=>{
   contexts.set(id,{id,label});redraw();say(t('已添加草稿标签，不执行，也不会发送给模型。','Draft label added; it is not executed or sent to the model.'));toggle(false);
  });
 }
 at.addEventListener('click',()=>toggle(popup.hidden));
 node.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!popup.hidden){e.stopPropagation();e.preventDefault();toggle(false);}
  else if(!popup.hidden&&['ArrowDown','ArrowUp'].includes(e.key)){
   e.preventDefault();
   const all=[...popup.querySelectorAll('button')], i=all.indexOf(document.activeElement);
   all[(i+(e.key==='ArrowDown'?1:all.length-1))%all.length]?.focus();
  }
 });
 node.addEventListener('focusout',e=>{if(!node.contains(e.relatedTarget))toggle(false,false);});
 voice.addEventListener('click',()=>say(t('语音输入尚未开放。没有访问或开启麦克风。','Voice input is not available. No microphone has been accessed.')));
 function acceptDraft(staged,refs){
  if(files.size||contexts.size||pending||(!staged.length&&!refs.length))return false;
  for(const f of staged)files.set(f.id,f);
  for(const c of refs)contexts.set(c.id,c);
  redraw();
  say(t('已保留当前草稿的本机附件和引用，不会发送给模型。','Local draft attachments and references were kept. They are not sent to the model.'));
  return true;
 }
 async function moveDraftTo(target){
  if(typeof target?.acceptDraft!=='function')return;
  await queue;
  const staged=[...files.values()].filter(f=>!f.discarding),refs=[...contexts.values()];
  if(!target.acceptDraft(staged,refs))return;
  for(const f of staged)files.delete(f.id);
  for(const c of refs)contexts.delete(c.id);
  redraw();
  if(!files.size&&!contexts.size&&!pending)say('');
 }
 return {node,tray,moveDraftTo,acceptDraft,bindDropTarget};
};
