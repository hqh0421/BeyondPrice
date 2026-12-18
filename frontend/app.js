
import { api, ApiError, protocol, newKey } from './api.js';
import { MARKETS, marketOf, normalizeInstruments, state, TERMINAL, titleFor, instrument, visibleDraft, visibleRun, asUTC, onlyObjects, instrumentBusy, canSubmit } from './model.js';
import { $, paint, paintDrawer } from './view.js';
import { mountLocalData } from './local-data.js';

const watching=new Set();
let drawer=null, opener=null, feedbackTimer=0;
const el=$('#drawer');
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function identifyOpener(node) {
 const zone=node?.closest('#main')?'#main':'#top', action=node?.dataset.action, value=node?.dataset.v;
 const matches=Array.from(document.querySelectorAll(zone+' [data-action]')).filter(b=>b.dataset.action===action&&b.dataset.v===value);
 return {node,zone,action,value,index:Math.max(0,matches.indexOf(node))};
}
function restoreOpener() {
 if(opener?.node?.isConnected&&opener.node.getClientRects().length)return opener.node;
 if(opener?.action){
  const matches=Array.from(document.querySelectorAll(opener.zone+' [data-action]')).filter(b=>b.dataset.action===opener.action&&b.dataset.v===opener.value);
  if(matches[opener.index])return matches[opener.index];
 }
 return $('[data-action=history]');
}
function flash(message) {
 const box=$('#feedback');box.textContent=message;box.classList.add('show');
 clearTimeout(feedbackTimer); feedbackTimer=setTimeout(()=>box.classList.remove('show'),2600);
}
function redraw(drawerToo=false) {
 paint(state);
 if(drawerToo&&drawer&&el.open)paintDrawer(state,drawer.type,drawer.evidenceId);
}
function currentRun(runId){return state.runs.get(runId);}
function connectQuestion() {
 const textarea=$('#question'), button=$('[data-action=submit]');
 if(textarea&&button)button.disabled=!textarea.value.trim()||!canSubmit(state,state.selectedId);
}
function closeDrawer() { if(el.open)el.close(); }
function openDrawer(type,id,origin) {
 if(!el.open)opener=identifyOpener(origin);
 drawer={type,evidenceId:id};
 paintDrawer(state,type,id);
 if(!el.open)el.showModal();
 $('#drawer-title')?.focus({preventScroll:true});
 if(type==='history')loadHistory();
 if(type==='evidence'){
  const r=visibleRun(state);
  if(r&&r.report&&r.evidenceData===undefined&&!r.evidenceLoading)readEvidence(r);
 }
}
el.addEventListener('close',()=>{
 if(el.open)return;
 if(drawer?.type==='history')state.history.editor=null;
 drawer=null;
 const f=document.activeElement;
 if(f===document.body||el.contains(f)||!f?.isConnected)restoreOpener()?.focus({preventScroll:true});
 opener=null;
});

async function loadInstruments() {
 state.loading=true;state.instrumentsError=null;redraw();
 try {
  const res=await api.instruments();
  state.items=normalizeInstruments(res.instruments);
  if(!state.items.length)throw protocol('没有收到能显示的 A 股或加密货币合成标的。');
  const first=state.items.find(x=>marketOf(x)==='stock')||state.items[0];
  const chosen=instrument(state)||first;
  state.selectedId=chosen.id;state.market=marketOf(chosen);
  state.initialized=true;
 } catch (error) {state.instrumentsError=error;}
 finally {state.loading=false;redraw(drawer?.type==='history');}
 if(state.initialized&&state.recovery.phase==='pending')recoverWorkspace();
}
function selectInstrument(id, origin) {
 const item=state.items.find(x=>x.id===id);if(!item)return;
 state.selectionTouched=true;
 state.selectedId=id;state.market=marketOf(item);state.mobileMarketOpen=false;
 if(drawer)closeDrawer();
 redraw();
 if(origin==='rail') {
  const btn=Array.from(document.querySelectorAll('[data-action=instrument]')).find(x=>x.dataset.v===id);
  (btn?.getClientRects().length?btn:$('#main'))?.focus({preventScroll:true});
 } else $('#main')?.focus({preventScroll:true});
}
function changeMarket(m) {
 if(!MARKETS[m])return;
 state.selectionTouched=true;
 state.market=m;
 const first=state.items.find(x=>marketOf(x)===m);
 if(marketOf(instrument(state))!==m)state.selectedId=first?.id??null;
 if(drawer)closeDrawer();
 redraw();
 document.querySelector('[data-action=market][data-v="'+m+'"]')?.focus({preventScroll:true});
}
async function recoverWorkspace() {
 const recovery=state.recovery;
 if(recovery.phase==='loading')return;
 const initial=!recovery.loaded;
 recovery.phase='loading';recovery.error=null;redraw(drawer?.type==='history');
 try {
  const {active,latest,overflow}=await api.workspace();
  const known=new Map(state.items.map(item=>[item.id,item]));
  for(const entry of [...active,...latest]){
   const old=currentRun(entry.runId);
   if(!known.has(entry.instrumentId)||(old&&(old.jobId!==entry.jobId||old.instrumentId!==entry.instrumentId))){
    throw protocol('恢复记录与本机标的或任务编号不一致。');
   }
  }
  const upsert=summary=>{
   const old=currentRun(summary.runId);
   if(old){
    if(!TERMINAL.has(old.status)&&(TERMINAL.has(summary.status)||old.status!=='cancel_requested')){
     old.status=summary.status;
    }
    return old;
   }
   const entry={...summary,fromHistory:true,recovered:!TERMINAL.has(summary.status),
    report:null,error:null,events:[],seenEvents:new Set(),cursor:null,paused:false};
   state.runs.set(entry.runId,entry);return entry;
  };
  const activeByInstrument=new Map();
  for(const summary of active){
   const entry=upsert(summary);
   if(!TERMINAL.has(entry.status)&&!activeByInstrument.has(entry.instrumentId)){
    activeByInstrument.set(entry.instrumentId,entry);
   }
  }
  for(const summary of latest){
   const entry=upsert(summary), open=currentRun(state.openRuns.get(entry.instrumentId));
   if(!activeByInstrument.has(entry.instrumentId)&&(!open||
      (TERMINAL.has(open.status)&&!open.explicitHistory&&entry.createdAt>=open.createdAt))){
    state.openRuns.set(entry.instrumentId,entry.runId);
   }
  }
  for(const [id,entry] of activeByInstrument)state.openRuns.set(id,entry.runId);
  if(initial&&!state.selectionTouched&&!activeByInstrument.has(state.selectedId)&&activeByInstrument.size){
   state.selectedId=activeByInstrument.values().next().value.instrumentId;
   state.market=marketOf(known.get(state.selectedId));
  }
  recovery.loaded=true;recovery.phase=overflow?'overflow':'ready';
  for(const entry of state.runs.values()){
   if(!TERMINAL.has(entry.status)||state.openRuns.get(entry.instrumentId)===entry.runId&&!entry.report){
    observe(entry);
   }
  }
 } catch(error){recovery.phase='error';recovery.error=error;}
 finally {redraw(drawer?.type==='history');}
}
async function loadHistory(append=false) {
 const h=state.history;
 if(append&&(h.loading||!h.next))return;
 h.controller?.abort();
 const controller=new AbortController(), epoch=++h.epoch;
 const cursor=append?h.next:null;
 const focusMore=append&&document.activeElement?.dataset.action==='history-more';
 let firstNew;
 h.controller=controller;
 h.loading=true;h.error=null;
 if(!append){h.records=[];h.next=null;}
 if(drawer?.type==='history')paintDrawer(state,'history');
 try {
  const result=await api.history(h.view,h.query,cursor,controller.signal);
  if(epoch!==h.epoch)return;
  const seen=new Set(h.records.map(row=>row.runId));
  const added=append?result.runs.filter(row=>!seen.has(row.runId)):result.runs;
  firstNew=added[0]?.runId;
  h.records=append?[...h.records,...added]:added;
  h.next=result.next;
 } catch(error){if(epoch===h.epoch&&!controller.signal.aborted)h.error=error;}
 finally {
  if(epoch===h.epoch){
   h.loading=false;
   if(drawer?.type==='history'){
    paintDrawer(state,'history');
    if(focusMore&&firstNew&&document.activeElement?.id==='drawer-title'){
     Array.from(el.querySelectorAll('[data-action=open-history]:not(:disabled)')).find(node=>node.dataset.v===firstNew)?.focus();
    }
   }
  }
 }
}
function pickHistoryView(view) {
 const h=state.history;
 if(!['recent','archived'].includes(view)||h.view===view||h.mutation)return;
 h.view=view;h.editor=null;h.mutationError=null;h.announcement='';
 loadHistory();
}
function openHistoryEditor(id) {
 const h=state.history,row=h.records.find(item=>item.runId===id);
 if(!row||h.mutation)return;
 h.editor={id,version:row.version,draft:row.title||''};
 h.mutationError=null;paintDrawer(state,'history');
 const input=$('#history-title-input');input?.focus();input?.select();
}
async function editHistory(id,patch) {
 const h=state.history;
 if(h.mutation||!drawer||drawer.type!=='history')return;
 h.mutation={id};h.mutationError=null;h.announcement='';paintDrawer(state,'history');
 let reload=false;
 try {
  await api.editHistory(id,patch);
  h.editor=null;reload=true;
  h.announcement=Object.hasOwn(patch,'title')?'展示标题已更新。':
    patch.archived?'已归档。可在「已归档」中恢复。':'已恢复到研究历史。';
 }catch(error){
  h.mutationError=error;
  if(error.code==='HISTORY_CONFLICT'&&h.editor?.id===id)h.editor.stale=true;
 }finally{
  h.mutation=null;
  if(drawer?.type==='history'){
   if(reload)loadHistory();else paintDrawer(state,'history');
  }
 }
}
function reopenHistory(id, live=false) {
 const r=currentRun(id);
 const summary=live?(r&&!TERMINAL.has(r.status)?r:null):state.history.records.find(entry=>entry.runId===id);
 if(!summary||!state.items.some(item=>item.id===summary.instrumentId))return;
 if(!live&&instrumentBusy(state,summary.instrumentId))return;
 if(r&&(r.jobId!==summary.jobId||r.instrumentId!==summary.instrumentId)){
  state.history.error=protocol('记录与本页任务不一致，已停止打开。');
  paintDrawer(state,'history');return;
 }
 const entry=r||{...summary,fromHistory:true,report:null,error:null,events:[],seenEvents:new Set(),cursor:null,paused:false};
 entry.explicitHistory=!live;
 state.runs.set(id,entry);
 state.openRuns.set(entry.instrumentId,id);
 selectInstrument(entry.instrumentId,'history');
 const thread=$('#main .thread');if(thread)thread.scrollTop=0;
 observe(entry);
 flash(live?'已返回正在处理的任务':'已打开原研究记录，没有发起新研究');
}
function recordDraft(name, value) {
 if(!state.selectedId)return;
 const d=visibleDraft(state,state.selectedId);
 state.drafts.set(state.selectedId,{...d,[name]:value});
}
function submitKey(body) {return JSON.stringify([body.instrument_id,body.question,body.as_of??'']);}

async function submit() {
 const item=instrument(state);if(!item||!canSubmit(state,item.id))return;
 const question=visibleDraft(state,item.id).question.trim();
 if(!question)return;
 if(question.length>500){state.draftErrors.set(item.id,new ApiError('client.length','问题最多 500 个字符。'));redraw();return;}
 let as_of;
 try {as_of=asUTC(visibleDraft(state,item.id).asOf);}
 catch(error){state.draftErrors.set(item.id,error);redraw();return;}
 const body={instrument_id:item.id,question,...(as_of?{as_of}:{})};
 const slot=submitKey(body), key=state.pendingKeys.get(slot)||newKey();
 state.pendingKeys.set(slot,key);
 state.submits.set(item.id,{loading:true,body});state.draftErrors.delete(item.id);redraw();
 let rediscover=false;
 try {
  const r=await api.start(body,key);
  state.pendingKeys.delete(slot);
  const existing=state.runs.get(r.run_id);
  if(existing&&(existing.jobId!==r.job_id||existing.instrumentId!==item.id))throw protocol('研究编号与原请求不一致，已停止展示。');
  const entry=existing||{
   runId:r.run_id,jobId:r.job_id,instrumentId:item.id,question,asOf:as_of,createdAt:Date.now(),
   status:r.status,report:null,error:null,events:[],seenEvents:new Set(),cursor:null,paused:false
  };
  state.runs.set(entry.runId,entry);state.openRuns.set(item.id,entry.runId);
  const draft=visibleDraft(state,item.id);
  if(draft.question.trim()===question)state.drafts.set(item.id,{...draft,question:''});
  observe(entry);
 } catch (error) {
  const knownRejected=error instanceof ApiError&&error.status>=400&&error.status<500&&error.status!==408&&error.status!==429;
  rediscover=!knownRejected||error.code==='INSTRUMENT_BUSY';
  if(knownRejected)state.pendingKeys.delete(slot);
  state.draftErrors.set(item.id,error);
 } finally {
  state.submits.delete(item.id);
  if(rediscover)recoverWorkspace();else redraw(drawer?.type==='history');
 }
}
function assertIds(r, dto) {
 if(dto.run_id!==r.runId||dto.job_id!==r.jobId)throw protocol('研究记录与原任务不一致，未展示返回内容。');
}
const eventNames={
 queued:'任务已排队',running:'正在处理',started:'服务已开始研究',cancel_requested:'收到停止请求',
 succeeded:'研究完成',partial:'仅完成部分研究',failed:'服务报告失败',cancelled:'研究已停止',
 reclaimed:'已接续原任务',research_started:'读取合成资料',evidence_collected:'服务已收集证据',report_ready:'报告已生成'
};
async function readEvents(r) {
 if(r.eventsBusy)return;r.eventsBusy=true;
 try {
  const d=await api.events(r.jobId,r.cursor);
  if(d.next_cursor!=null&&String(d.next_cursor)!=='')r.cursor=d.next_cursor;
  for(const event of onlyObjects(d.events)){
   if(event.job_id&&event.job_id!==r.jobId)continue;
   if(event.run_id&&event.run_id!==r.runId)continue;
   const token=event.type||event.event_type||event.kind||event.status||'';
   const type=eventNames[token]?token:String(token).split('.').at(-1);
   const status=event.status||event.payload?.status||event.data?.status||'';
   const time=event.occurred_at||event.created_at||event.timestamp||event.at||'';
   const key=event.id??event.event_id??event.cursor??event.seq??event.sequence??[token,status,time].join('|');
   if(r.seenEvents.has(String(key)))continue;
   r.seenEvents.add(String(key));r.events.push({display:eventNames[type]||eventNames[status]||'收到任务状态事件',time:typeof time==='string'?time:''});
  }
  r.events=r.events.slice(-32);r.eventsUnavailable=false;
 } catch {r.eventsUnavailable=true;}
 finally {r.eventsBusy=false;if(visibleRun(state)===r&&state.mode==='desk')redraw();}
}
function matchesHistory(report,r) {
 const item=state.items.find(x=>x.id===r.instrumentId);
 if(!item||report.synthetic!==true||report.question!==r.question)return false;
 if(report.as_of==null||report.scope_key==null){
  return report.result==='abstained'&&report.as_of==null&&report.scope_key==null&&
   Array.isArray(report.evidence)&&!report.evidence.length&&Array.isArray(report.facts)&&!report.facts.length;
 }
 const expectedSuffix=':'+item.instrument_type+':'+item.id+':'+item.quote_currency;
 return Date.parse(report.as_of)===Date.parse(r.asOf)&&typeof report.scope_key==='string'&&
  report.scope_key.startsWith(item.market+':')&&report.scope_key.endsWith(expectedSuffix);
}
async function readReport(r) {
 if(r.reportBusy)return;r.reportBusy=true;
 if(visibleRun(state)===r&&!r.report)redraw();
 try {
  const detail=await api.run(r.runId);assertIds(r,detail);
  if(TERMINAL.has(detail.status)){
   r.status=detail.status;
   if(detail.status==='succeeded'||detail.status==='partial'){
    const report=detail.report;
    if(report&&r.fromHistory&&!matchesHistory(report,r)){
     throw protocol('报告与这次研究的问题或资料时点不符，未展示返回内容。');
    }
    r.report=report&&typeof report==='object'&&!Array.isArray(report)?report:null;
   }
   else r.report=null;
   if((detail.status==='succeeded'||detail.status==='partial')&&!r.report)r.error=protocol('服务已结束，但暂未提供可核对的报告。');
   else r.error=null;
  }
 } catch(error) {r.error=error;}
 finally {r.reportBusy=false;if(visibleRun(state)===r)redraw(drawer?.type==='evidence');}
}
async function readEvidence(r) {
 if(r.evidenceLoading)return;r.evidenceLoading=true;r.evidenceError=null;
 if(drawer?.type==='evidence'&&visibleRun(state)===r)paintDrawer(state,drawer.type,drawer.evidenceId);
 try {
  const res=await api.evidence(r.runId);
  if(res.run_id!==r.runId)throw protocol('证据不属于当前研究记录，未展示。');
  r.evidenceData=res.evidence;
 } catch(error){r.evidenceError=error;}
 finally {r.evidenceLoading=false;if(visibleRun(state)===r)redraw(drawer?.type==='evidence');}
}
async function observe(r) {
 if(watching.has(r.runId))return;
 r.paused=false;r.error=null;
 watching.add(r.runId);
 const wasActive=!TERMINAL.has(r.status);
 let failures=0, startAt=Date.now(),tries=0;
 try {
  if(TERMINAL.has(r.status)){
   readEvents(r);
   if(r.status==='succeeded'||r.status==='partial')await readReport(r);
   return;
  }
  while(!TERMINAL.has(r.status)){
   if(++tries>75||Date.now()-startAt>75_000){
    r.paused=true;r.error=new ApiError('client.poll_limit','已暂停自动查询。可继续读取原任务，不会重复提交。',{retryable:true});break;
   }
   try{
    const j=await api.job(r.jobId);assertIds(r,j);
    if(!TERMINAL.has(r.status)&&(r.status!=='cancel_requested'||TERMINAL.has(j.status)||j.status==='cancel_requested'))r.status=j.status;
    failures=0;r.error=null;readEvents(r);
    if(visibleRun(state)===r)redraw(drawer?.type==='history');
    if(TERMINAL.has(r.status)){
     if(r.status==='succeeded'||r.status==='partial')await readReport(r);
     break;
    }
   }catch(error){
    r.error=error;failures++;
    if(!error.retryable||failures>=3){r.paused=true;break;}
   }
   await wait(failures?1600:820);
  }
 }finally{
  watching.delete(r.runId);
  if(visibleRun(state)===r)redraw(drawer?.type==='history');
  if(wasActive&&TERMINAL.has(r.status)&&drawer?.type==='history'&&state.history.view==='recent'&&!state.history.mutation&&!state.history.editor)loadHistory();
 }
}
async function cancel(r) {
 if(!r||r.cancelling||TERMINAL.has(r.status)||r.status==='cancel_requested')return;
 r.cancelling=true;redraw();
 try {
  const receipt=await api.cancel(r.jobId);
  if(receipt?.job_id&&receipt.job_id!==r.jobId||receipt?.run_id&&receipt.run_id!==r.runId)throw protocol('停止回执与当前任务不一致。');
  // Acknowledged stop request, not a confirmed stopped job. Poll for the authoritative outcome.
  if(!TERMINAL.has(r.status))r.status='cancel_requested';
  if(!watching.has(r.runId)&&!TERMINAL.has(r.status))observe(r);
 } catch(error){
  r.error=error;
  if(!watching.has(r.runId)&&!TERMINAL.has(r.status))r.paused=true;
 } finally {r.cancelling=false;if(visibleRun(state)===r)redraw();}
}
document.addEventListener('input',e=>{
 if(e.target.id==='question'){recordDraft('question',e.target.value);connectQuestion();}
 if(e.target.id==='as-of')recordDraft('asOf',e.target.value);
 if(e.target.id==='history-query')state.history.draft=e.target.value;
 if(e.target.id==='history-title-input'&&state.history.editor)state.history.editor.draft=e.target.value;
});
el.addEventListener('submit',e=>{
 if(e.target.id==='history-search'){
  e.preventDefault();
  const h=state.history;if(h.mutation)return;
  h.query=h.draft.trim();h.editor=null;h.mutationError=null;h.announcement='';
  loadHistory();return;
 }
 if(e.target.id==='history-rename'){
  e.preventDefault();
  const h=state.history,edit=h.editor;if(!edit||edit.stale||h.mutation)return;
  const title=edit.draft.trim()||null;
  if(title&&Array.from(title).length>80)return;
  editHistory(edit.id,{version:edit.version,title});
 }
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!el.open&&state.mobileMarketOpen){e.preventDefault();state.mobileMarketOpen=false;redraw();$('#top [data-action=mobile-market]')?.focus();return;}
 if(e.target.id==='question'&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
  e.preventDefault(); if(!$('[data-action=submit]')?.disabled)submit();
 }
});
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-action]');if(!b)return;
 const action=b.dataset.action, id=b.dataset.v;
 switch(action){
 case 'market':changeMarket(id);break;
 case 'instrument':selectInstrument(id,'rail');break;
 case 'mobile-market':{
  state.mobileMarketOpen=!state.mobileMarketOpen;redraw();
  if(state.mobileMarketOpen)$('#rail [data-action=mobile-market]')?.focus();else $('#top [data-action=mobile-market]')?.focus();
  break;
 }
 case 'mode':{
  state.mode=id==='desk'?'desk':'learn';redraw();
  $('[data-action=mode][data-v="'+state.mode+'"]')?.focus({preventScroll:true});break;
 }
 case 'retry-instruments':if(!state.loading)loadInstruments();break;
 case 'idea': {
  const old=visibleDraft(state,state.selectedId).question;
  if(old.trim()){
   if(old!==id)flash('输入框已有草稿。已保留原问题，清空后可填入示例。');
   $('#question')?.focus();break;
  }
  recordDraft('question',id);redraw();
  $('#question')?.focus();break;
 }
 case 'submit':submit();break;
 case 'cancel':cancel(currentRun(id));break;
 case 'resume':{const r=currentRun(id);if(r)observe(r);break;}
 case 'retry-report':{const r=currentRun(id);if(r)readReport(r);break;}
 case 'retry-evidence':{const r=currentRun(id);if(r)readEvidence(r);break;}
 case 'history':openDrawer('history',undefined,b);break;
 case 'evidence':openDrawer('evidence',id,b);break;
 case 'drawer-close':closeDrawer();break;
 case 'open-history':reopenHistory(id);break;
 case 'open-active':reopenHistory(id,true);break;
 case 'retry-history':{
  if(state.history.mutation)break;
  state.history.editor=null;state.history.mutationError=null;loadHistory();break;
 }
 case 'history-tab':pickHistoryView(id);break;
 case 'history-more':loadHistory(true);break;
 case 'rename-history':openHistoryEditor(id);break;
 case 'cancel-rename':{
  const h=state.history;if(h.mutation)break;
  h.editor=null;h.mutationError=null;paintDrawer(state,'history');
  Array.from(el.querySelectorAll('[data-action=rename-history]')).find(node=>node.dataset.v===id)?.focus();break;
 }
 case 'archive-history':
 case 'restore-history':{
  const row=state.history.records.find(item=>item.runId===id);
  if(row)editHistory(id,{version:row.version,archived:action==='archive-history'});
  break;
 }
 case 'retry-workspace':recoverWorkspace();break;
 }
});
if(location.protocol==='file:'){
 state.loading=false;state.instrumentsError=new ApiError('client.origin','请通过价格之外的同源本机服务打开前端，而不是直接双击文件。');
 redraw();
}else{
 mountLocalData();loadInstruments();
}
