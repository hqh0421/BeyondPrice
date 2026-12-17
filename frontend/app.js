
import { api, ApiError, protocol, newKey } from './api.js';
import { MARKETS, marketOf, normalizeInstruments, state, TERMINAL, titleFor, instrument, visibleDraft, visibleRun, asUTC, onlyObjects } from './model.js';
import { $, paint, paintDrawer } from './view.js';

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
 if(textarea&&button){
  const r=visibleRun(state), submitting=state.submits.get(state.selectedId)?.loading;
  button.disabled=!textarea.value.trim()||!!submitting||!!(r&&!TERMINAL.has(r.status));
 }
}
function closeDrawer() { if(el.open)el.close(); }
function openDrawer(type,id,origin) {
 if(!el.open)opener=identifyOpener(origin);
 drawer={type,evidenceId:id};
 paintDrawer(state,type,id);
 if(!el.open)el.showModal();
 $('#drawer-title')?.focus({preventScroll:true});
 if(type==='evidence'){
  const r=visibleRun(state);
  if(r&&r.report&&r.evidenceData===undefined&&!r.evidenceLoading)readEvidence(r);
 }
}
el.addEventListener('close',()=>{
 if(el.open)return;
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
 finally {state.loading=false;redraw();}
}
function selectInstrument(id, origin) {
 const item=state.items.find(x=>x.id===id);if(!item)return;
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
 state.market=m;
 const first=state.items.find(x=>marketOf(x)===m);
 if(marketOf(instrument(state))!==m)state.selectedId=first?.id??null;
 if(drawer)closeDrawer();
 redraw();
 document.querySelector('[data-action=market][data-v="'+m+'"]')?.focus({preventScroll:true});
}
function recordDraft(name, value) {
 if(!state.selectedId)return;
 const d=visibleDraft(state,state.selectedId);
 state.drafts.set(state.selectedId,{...d,[name]:value});
}
function submitKey(body) {return JSON.stringify([body.instrument_id,body.question,body.as_of??'']);}

async function submit() {
 const item=instrument(state);if(!item||state.submits.get(item.id)?.loading)return;
 const active=visibleRun(state);if(active&&!TERMINAL.has(active.status))return;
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
  if(knownRejected)state.pendingKeys.delete(slot);
  state.draftErrors.set(item.id,error);
 } finally {
  state.submits.delete(item.id);redraw();
 }
}
function assertIds(r, dto) {
 if(dto.run_id!==r.runId||dto.job_id!==r.jobId)throw protocol('研究记录与原任务不一致，未展示返回内容。');
}
const eventNames={
 queued:'任务已排队',running:'正在处理',started:'服务已开始研究',cancel_requested:'收到停止请求',
 succeeded:'研究完成',partial:'仅完成部分研究',failed:'服务报告失败',cancelled:'研究已停止',
 research_started:'读取合成资料',evidence_collected:'服务已收集证据',report_ready:'报告已生成'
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
async function readReport(r) {
 if(r.reportBusy)return;r.reportBusy=true;
 try {
  const detail=await api.run(r.runId);assertIds(r,detail);
  if(TERMINAL.has(detail.status)){
   r.status=detail.status;
   if(detail.status==='succeeded'||detail.status==='partial')r.report=detail.report&&typeof detail.report==='object'&&!Array.isArray(detail.report)?detail.report:null;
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
    if(r.status!=='cancel_requested'||TERMINAL.has(j.status)||j.status==='cancel_requested')r.status=j.status;
    failures=0;r.error=null;readEvents(r);
    if(visibleRun(state)===r)redraw();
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
 }finally{watching.delete(r.runId);if(visibleRun(state)===r)redraw();}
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
  recordDraft('question',old.trim()?([old,id].join('\n')).slice(0,500):id);
  redraw();$('#question')?.focus();break;
 }
 case 'submit':submit();break;
 case 'cancel':cancel(currentRun(id));break;
 case 'resume':{const r=currentRun(id);if(r)observe(r);break;}
 case 'retry-report':{const r=currentRun(id);if(r)readReport(r);break;}
 case 'retry-evidence':{const r=currentRun(id);if(r)readEvidence(r);break;}
 case 'history':openDrawer('history',undefined,b);break;
 case 'evidence':openDrawer('evidence',id,b);break;
 case 'drawer-close':closeDrawer();break;
 case 'open-history':{
  const r=currentRun(id);if(!r)return;
  state.openRuns.set(r.instrumentId,r.runId);
  selectInstrument(r.instrumentId,'history');flash('已打开该记录的原标的');break;
 }
 }
});
if(location.protocol==='file:'){
 state.loading=false;state.instrumentsError=new ApiError('client.origin','请通过价格之外的同源本机服务打开前端，而不是直接双击文件。');
 redraw();
}else loadInstruments();
