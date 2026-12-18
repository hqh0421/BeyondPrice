
import { MARKETS, marketOf, instrument, visibleRun, visibleDraft, titleFor, onlyObjects, qualityLabel, scopeLabel, sampleCutoff, questionIdeas, TERMINAL, instrumentBusy, canSubmit } from './model.js';

export const $ = q => document.querySelector(q);
const escMap={'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'};
export const txt = x => String(x??'').replace(/[&<>"']/g,c=>escMap[c]);
const shapes={
 chat:'M21 11c0 4.2-3.9 7-9 7H7l-4 3V9c0-3.4 3.9-6 9-6s9 3.1 9 8ZM7 9h9m-9 4h6',
 layers:'m3 8 9-5 9 5-9 5-9-5Zm0 4 9 5 9-5M3 16l9 5 9-5',
 file:'M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h7',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
 close:'m6 6 12 12M6 18 18 6',send:'M12 19V5m-6 6 6-6 6 6',
 stop:'M6 6h12v12H6z',chev:'M9 6l6 6-6 6',tick:'m5 12 4 4 10-10',
 panel:'M3 4h18v16H3zM9 4v16',plus:'M12 5v14M5 12h14',
 info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 8h.01'
};
export const icon=(key,n=17)=>`<svg viewBox="0 0 24 24" width="${n}" height="${n}" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${shapes[key]}"/></svg>`;
const btn=(name,label,val,cls='',k='',attrs='')=>`<button type="button" class="${cls}" data-action="${name}" ${val===undefined?'':'data-v="'+txt(val)+'"'} ${attrs}>${k?icon(k,15):''}${txt(label)}</button>`;
const tag=(label)=>`<span class="tag">${txt(label)}</span>`;
const textValue=v=>v===null||v===undefined?'未提供':typeof v==='string'||typeof v==='number'?txt(v):typeof v==='boolean'?(v?'是':'否'):'见原始证据';
const toolStatus=(r)=>r?.paused?'状态读取已暂停':r?.cancelling?'正在请求停止':titleFor(r?.status);
const row=(head,val)=>val!==undefined&&val!==null&&val!==''?`<div class="kv"><dt>${head}</dt><dd>${txt(val)}</dd></div>`:'';

function rail(s){
 const list=s.items.filter(x=>marketOf(x)===s.market);
 return `<div class="rail-title">工作台</div><div class="current-nav">${icon('chat',16)}<span>AI 投研</span><i></i></div>
 <section class="markets"><div class="rail-title">研究对象</div>
 <div class="segment" role="group" aria-label="市场">
 ${Object.entries(MARKETS).map(([key,name])=>btn('market',name,key,'','', 'aria-pressed="'+(key===s.market)+'"')).join('')}
 </div>
 ${s.loading?'<p class="rail-hint">正在读取标的</p>':s.instrumentsError?'<p class="rail-hint">未能取得标的</p>'+btn('retry-instruments','重试',undefined,'outline'):list.length?`<div class="instrument-list">${list.map(x=>`<button type="button" class="instrument" data-action="instrument" data-v="${txt(x.id)}" aria-pressed="${x.id===s.selectedId}"><span><strong>${txt(x.name||x.id)}</strong><small>${txt(x.venue||x.instrument_type||x.id)} · ${txt(x.quote_currency||'样本')}</small></span>${icon('chev',13)}</button>`).join('')}</div>`:'<p class="rail-hint">这个市场暂无合成样本</p>'}
 </section>
 <div class="density"><div class="rail-title">界面密度</div><div class="segment" role="group" aria-label="界面密度">${[['learn','入门'],['desk','专业']].map(([k,t])=>btn('mode',t,k,'','','aria-pressed="'+(s.mode===k)+'"')).join('')}</div></div>`;
}
function notice(error){
 if(!error)return '';
 return `<div class="notice" role="alert"><strong>${txt(error.message||error)}</strong>${error.requestId?'<small>请求编号 '+txt(error.requestId)+'</small>':''}</div>`;
}
function starter(item){
 return `<div class="starter"><div class="agent-mark">${icon('chat',20)}</div><h2>你想核对什么？</h2><p>用合成样本练习从结论查到原文。这里不读取真实行情。</p><div class="suggestions" aria-label="示例问题">${questionIdeas(item).map(x=>btn('idea',x,x,'chip')).join('')}</div><p class="starter-path">选择示例，编辑后发送；报告里的引用可以点开核对。</p></div>`;
}
function citations(list){
 if(!Array.isArray(list)||!list.length)return '';
 return `<span class="cites">${list.slice(0,12).filter(x=>typeof x==='string').map(x=>btn('evidence',x,x,'cite','file')).join('')}</span>`;
}
const reportEvidence=r=>onlyObjects(r?.evidenceData||r?.report?.evidence);
function report(r,s){
 const value=r.report;
 if(!value&&r.reportBusy)return '<div class="blank-note" role="status">正在读取已保存的报告…</div>';
 if(!value)return `<div class="blank-note">服务还没提供可读取的报告。${btn('retry-report','重新读取',r.runId,'outline')}</div>`;
 const quality=Object.hasOwn(qualityLabel,value.result)?qualityLabel[value.result]:null;
 if(!quality)return `<div class="notice" role="alert">报告状态未被识别。没有呈现未验证内容。${btn('retry-report','重新读取',r.runId,'outline')}</div>`;
 const facts=onlyObjects(value.facts), conclusions=onlyObjects(value.interpretations),limits=onlyObjects(value.limitations), checks=onlyObjects(value.next_checks);
 const reading=conclusions.length?`<section class="reading"><h2>${s.mode==='learn'?'先看结论':'研究解读'}</h2><ul>${conclusions.map(f=>`<li>${txt(f.text)}${citations(f.evidence_ids)}</li>`).join('')}</ul></section>`:'';
 return `<article class="report">
 <div class="report-head"><span>${icon('chat',15)}研究员</span>${tag(quality)}${reportEvidence(r).length||facts.some(x=>Array.isArray(x.evidence_ids)&&x.evidence_ids.length)?btn('evidence','检查证据',undefined,'plain','file'):''}</div>
 ${value.as_of||scopeLabel(value.scope_key)?`<p class="report-scope">${value.as_of?'截至 '+txt(value.as_of):''}${value.as_of&&scopeLabel(value.scope_key)?' · ':''}${txt(scopeLabel(value.scope_key))}</p>`:''}
 ${value.result==='abstained'?'<section class="result-message"><h2>这次资料不足</h2><p>服务没有足够的依据完成判断。以下是报告给出的限制条件和可以继续核对的事项。</p></section>':''}
 ${s.mode==='learn'?reading:''}
 ${facts.length?`<section><h2>原始事实</h2><dl class="facts">${facts.map(f=>`<div><dt>${txt(f.label||'事实')}</dt><dd>${textValue(f.value)}${f.unit?' <span>'+txt(f.unit)+'</span>':''}${citations(f.evidence_ids)}</dd></div>`).join('')}</dl></section>`:''}
 ${s.mode==='desk'?reading:''}
 ${limits.length?`<section class="limits"><h2>还有什么不确定</h2><ul>${limits.map(f=>`<li>${txt(f.text||f.code)}</li>`).join('')}</ul></section>`:''}
 ${checks.length?`<section><h2>接下来核对什么</h2><ul>${checks.map(f=>`<li>${txt(f.text)}${citations(f.evidence_ids)}</li>`).join('')}</ul></section>`:''}
 </article>`;
}
function ops(r,s){
 if(!r)return '';
 const events=(r.events||[]).slice(-6);
 return `<section class="ops" aria-label="任务详情">
 <h2>任务状态</h2><dl>${row('研究记录',r.runId)}${row('任务编号',r.jobId)}${row('当前状态',toolStatus(r))}</dl>
 ${events.length?`<ol>${events.map(e=>`<li>${icon('tick',13)}<span>${txt(e.display||titleFor(e.status)||'任务状态事件')}</span>${e.time?'<small>'+txt(e.time)+'</small>':''}</li>`).join('')}</ol>`:'<p class="muted">暂无服务事件</p>'}
 ${r.eventsUnavailable?'<p class="muted">事件暂不可读；任务状态仍以后端查询为准。</p>':''}</section>`;
}
function runArea(r,item,s) {
 const sub=s.submits.get(item.id);
 if(sub?.loading)return `<section class="transcript"><p class="user-question">${txt(sub.body.question)}</p><div class="status-line" role="status"><i></i> 正在提交研究问题</div></section>`;
 if(!r)return starter(item);
 const action=!TERMINAL.has(r.status)&&r.status!=='cancel_requested'&&!r.cancelling?btn('cancel','停止研究',r.runId,'outline','stop'):'';
 return `<section class="transcript"><p class="user-question">${txt(r.question||r.report?.question||'研究问题')}</p>
 <div class="status-row"><div class="status-line" role="status"><i class="${['queued','running','cancel_requested'].includes(r.status)&&!r.paused?'pulse':''}"></i>${txt(toolStatus(r))}${r.recovered?' · 已接回原任务':''}</div><div>${action}${r.paused?btn('resume','继续查询',r.runId,'outline','clock'):''}</div></div>
 ${notice(r.error)}
 ${r.status==='failed'?'<div class="blank-note">本次研究没有完成，未生成可使用的报告。</div>':r.status==='cancelled'?'<div class="blank-note">服务确认已停止。未完成的报告不会作为证据展示。</div>':TERMINAL.has(r.status)?report(r,s):''}
 ${s.mode==='desk'?ops(r,s):''}
 </section>`;
}
function recoveryNote(s,item) {
 const recovery=s.recovery;
 if(recovery.phase==='pending'||recovery.phase==='loading')return '<p class="muted recovery-note" role="status">正在核对本机任务，暂不能发起新研究。</p>';
 if(recovery.phase==='error'||recovery.phase==='overflow'){
  const message=recovery.phase==='error'?'暂未能核对本机任务。重新核对前不会重复提交。':'本机在途记录较多，请先处理已有任务，再重新核对。';
  return `<div class="notice recovery-note"><strong>${message}</strong>${btn('retry-workspace','重新核对任务',undefined,'outline','clock')}</div>`;
 }
 const current=visibleRun(s);
 if(instrumentBusy(s,item.id)&&current&&TERMINAL.has(current.status)){
  return '<p class="muted recovery-note">此标的还有未结束的任务，可从研究历史切回。</p>';
 }
 return '';
}
function composer(s,item) {
 const d=visibleDraft(s,item.id);
 return `<div class="composer">
 ${recoveryNote(s,item)}
 ${notice(s.draftErrors.get(item.id))}
 ${s.mode==='desk'?`<label class="cutoff" for="as-of"><span>研究截至（UTC，选填）</span><input id="as-of" type="datetime-local" value="${txt(d.asOf)}" step="1"><small>缺省：${sampleCutoff.replace('T',' ').replace('Z',' UTC')}</small></label>`:''}
 <div class="draftbox">
 <label class="sr" for="question">研究问题</label><textarea id="question" rows="2" maxlength="500" placeholder="问一句关于 ${txt(item.name||item.id)} 的问题">${txt(d.question)}</textarea>
 <button type="button" data-action="submit" class="submit" aria-label="发送研究问题" title="发送研究问题" ${!canSubmit(s,item.id)||!d.question.trim()?'disabled':''}>${icon('send',19)}</button>
 </div>
 <footer><span>Enter 发送 · Shift+Enter 换行</span><span>只使用合成证据；不连接实盘或账户</span></footer>
 </div>`;
}
export function paint(state) {
 const main=$('#main'), old=$('#question'), focused=old===document.activeElement;
 const selection=focused?[old.selectionStart,old.selectionEnd]:null, scroll=main.querySelector('.thread')?.scrollTop??0;
 document.body.classList.toggle('market-open',state.mobileMarketOpen);
 $('#market-panel').innerHTML=rail(state);
 const item=instrument(state), r=visibleRun(state);
 $('#top').innerHTML=`<div class="crumb"><button type="button" data-action="mobile-market" class="icon-only mobile-button" aria-label="${state.mobileMarketOpen?'关闭标的栏':'打开标的栏'}" aria-expanded="${state.mobileMarketOpen}">${icon('panel',19)}</button><span>价格之外</span>${icon('chev',12)}<strong>AI 投研</strong></div><div class="top-actions">${tag('合成样本 · 只读')}${btn('local-data','本机资料',undefined,'outline','layers','aria-haspopup="dialog"')}${btn('history','研究历史',undefined,'outline','clock','aria-haspopup="dialog"')}</div>`;
 if(!item) {
  main.innerHTML=`<section class="landing"><span class="agent-mark">${icon('layers',18)}</span><h1>价格之外</h1><p>${state.loading?'正在读取标的…':state.instrumentsError?'未取得合成标的。':'请选择有样本资料的市场与标的。'}</p>${notice(state.instrumentsError)}${state.instrumentsError?btn('retry-instruments','重试读取',undefined,'primary') :''}</section>`;
  return;
 }
 main.innerHTML=`<div class="research-shell"><div class="subject"><div><div class="eyebrow">${txt(MARKETS[marketOf(item)])} / ${txt(item.instrument_type||'样本')}</div><h1>${txt(item.name||item.id)}</h1></div><div class="scope-meta"><strong>${txt(item.id)}</strong><span>${txt([item.venue,item.quote_currency].filter(Boolean).join(' · '))}</span></div></div>
 <div class="thread" aria-label="当前研究">${runArea(r,item,state)}</div>${composer(state,item)}</div>`;
 const newThread=main.querySelector('.thread');if(newThread)newThread.scrollTop=scroll;
 const area=$('#question');
 if(area&&focused){area.focus({preventScroll:true});area.setSelectionRange(...selection);}
}
const valueLabel=item=>item?.label||item?.title||item?.name||item?.id||'证据';
function evidenceDetails(item) {
 const source=item.source;
 const sourceName=typeof source==='string'?source:source?.name||source?.title||source?.label||item.source_name||item.source_label;
 const detailRows=[
 ['证据编号',item.id],['资料版本',item.version||item.release||item.revision],['资料来源',sourceName],['标的',item.instrument_id],['出处',item.locator||item.location||item.page||source?.locator],['资料类型',item.type||item.kind],
 ['来源披露时间',item.published_at||source?.published_at],['有效可用时间',item.effective_available_at||item.available_at],
 ['数据开始',item.bar_start_at],['数据结束',item.bar_end_at],['系统观测时间',item.observed_at||item.retrieved_at||item.ingested_at||item.recorded_at],
 ['市场口径',scopeLabel(item.scope_key||item.scope)||[item.market,item.venue,item.instrument_type,item.quote_currency].filter(Boolean).join(' · ')]
 ].filter(([,v])=>typeof v==='string'||typeof v==='number');
 const raw = [item.original_text,item.excerpt,item.summary,item.quote,item.fragment,item.text,item.content].find(x=>typeof x==='string'&&x)!==undefined
  ? [item.original_text,item.excerpt,item.summary,item.quote,item.fragment,item.text,item.content].find(x=>typeof x==='string'&&x):null;
 const val=item.value!==undefined?item.value:item.value_text;
 return `<article class="evidence-card"><div class="eyebrow">合成证据</div><h3>${txt(valueLabel(item))}</h3>
 ${detailRows.length?`<dl>${detailRows.map(([l,v])=>row(l,v)).join('')}</dl>`:''}
 ${raw?`<blockquote>${txt(raw)}</blockquote>`:''}
 ${val!==undefined?`<div class="evidence-value"><strong>${textValue(val)}</strong> <span>${txt(item.unit||'')}</span></div>`:''}
 ${!raw&&val===undefined?'<p class="muted">该证据只提供标识和来源，服务未返回正文或数值。</p>':''}
 </article>`;
}
const recordTime=new Intl.DateTimeFormat('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
function recentResearch(state,items){
 const h=state.history,current=visibleRun(state),busy=Boolean(h.mutation);
 const active=[...state.runs.values()].filter(r=>!TERMINAL.has(r.status)).reverse();
 const render=(entry,live)=>{
  const item=items.find(i=>i.id===entry.instrumentId);
  const blocked=!item?'等待可用标的':!live&&instrumentBusy(state,entry.instrumentId)?'此标的正在研究':'';
  const time=Number.isFinite(entry.createdAt)?new Date(entry.createdAt):null;
  const record=`<button type="button" class="record" data-action="${live?'open-active':'open-history'}" data-v="${txt(entry.runId)}" aria-current="${current?.runId===entry.runId}" ${blocked?'disabled':''}>
  <span><strong>${txt(entry.title||entry.question||'研究记录')}</strong><small>${txt(item?.name||entry.instrumentId)}${time?' · <time datetime="'+txt(time.toISOString())+'" title="'+txt(time.toISOString())+'">'+txt(recordTime.format(time))+'</time>':''}</small></span>
  <small class="record-state">${txt(blocked||toolStatus(entry))}</small>${icon('chev',14)}</button>`;
  if(live)return record;
  const edit=h.editor?.id===entry.runId?h.editor:null, disabled=busy?'disabled':'';
  return `<article class="history-entry" data-run="${txt(entry.runId)}">${record}
  ${edit?`<form id="history-rename" class="history-rename">
    <label for="history-title-input">展示标题<span class="muted">留空恢复原始问题</span></label>
    <input id="history-title-input" type="text" maxlength="80" value="${txt(edit.draft)}" ${busy?'readonly':''}>
    <div>${btn('cancel-rename','取消',entry.runId,'plain','',disabled)}
    <button type="submit" class="outline" ${busy||edit.stale?'disabled':''}>保存标题</button></div>
   </form>`:`<div class="history-actions">
    ${btn('rename-history','重命名',entry.runId,'plain','',disabled)}
    ${btn(entry.archived?'restore-history':'archive-history',entry.archived?'恢复':'归档',entry.runId,'plain','',disabled)}
   </div>`}
  </article>`;
 };
 return `<p class="muted">打开记录可核对当时的报告与证据，不会重新提交。重命名只改展示标题。</p>
 <div class="segment history-tabs" role="group" aria-label="历史分组">${[['recent','未归档'],['archived','已归档']].map(([key,label])=>btn('history-tab',label,key,'','',`aria-pressed="${h.view===key}" ${busy?'disabled':''}`)).join('')}</div>
 <form id="history-search" class="history-search">
 <label class="sr" for="history-query">搜索研究记录</label>
 <input id="history-query" type="search" maxlength="80" value="${txt(h.draft)}" placeholder="搜索标题、原问题或代码" ${busy?'readonly':''}>
 <button type="submit" class="outline" ${busy?'disabled':''}>搜索</button></form>
 ${h.announcement?`<p class="muted" role="status">${txt(h.announcement)}</p>`:''}
 ${h.mutationError?notice(h.mutationError):''}
 ${active.length&&h.view==='recent'&&!h.query?`<section class="history-section"><h3>未结束任务</h3>${active.map(entry=>render(entry,true)).join('')}</section>`:''}
 <section class="history-section"><div class="history-head"><h3>${h.view==='archived'?'已归档研究':'已结束研究'}</h3>${btn('retry-history','刷新',undefined,'plain','','aria-label="刷新研究历史" '+(h.loading||busy?'disabled':''))}</div>
 ${h.loading?'<p class="muted" role="status">正在读取研究历史…</p>':''}
 ${h.error?notice(h.error):''}
 ${h.records.length?h.records.map(entry=>render(entry,false)).join(''):!h.loading&&!h.error?`<div class="blank-note">${h.query?'没有匹配的研究。':h.view==='archived'?'还没有已归档的研究。':'还没有已结束的研究。'}</div>`:''}
 ${h.next?btn('history-more','加载更多',undefined,'outline','',''+(h.loading||busy?'disabled':'')):''}
 </section>`;
}
export function paintDrawer(state, which, evidenceId) {
 const el=$('#drawer');
 if(!which)return;
 const r=visibleRun(state), all=reportEvidence(r), items=onlyObjects(state.items);
 let content='';
 if(which==='history'){
  content=recentResearch(state,items);
 } else {
  const matched=evidenceId?all.find(e=>e.id===evidenceId):null;
  content=`<p class="muted">${txt(items.find(i=>i.id===r?.instrumentId)?.name||'')} · 只展示本次研究提供的合成证据。</p>
  ${all.length?`<div class="evidence-index">${all.map(e=>btn('evidence',valueLabel(e),e.id,'chip','','aria-pressed="'+(matched?.id===e.id)+'"')).join('')}</div>`:''}
  ${matched?evidenceDetails(matched):evidenceId&&all.length?'<div class="blank-note">这一编号未出现在本次返回的证据中。</div>':all.length?all.map(evidenceDetails).join(''):'<div class="blank-note">这份报告没有返回可展示的原文或数据。</div>'}
  ${r?.evidenceLoading?'<p class="muted" role="status">正在读取证据接口…</p>':''}
  ${r?.evidenceError?notice(r.evidenceError)+btn('retry-evidence','重试读证据',r.runId,'outline'):''}`;
 }
 const key=which==='history'?JSON.stringify([which,state.history.view,state.history.query]):which;
 const last=el.dataset.pageKey===key?el.querySelector('.drawer-body')?.scrollTop||0:0;
 const active=document.activeElement;
 const selection=el.contains(active)?{id:active.id,action:active.dataset?.action,value:active.dataset?.v,
   range:typeof active.selectionStart==='number'?[active.selectionStart,active.selectionEnd]:null}:null;
 el.innerHTML=`<header class="drawer-heading"><div><div class="eyebrow">价格之外 · 合成样本</div><h2 id="drawer-title" tabindex="-1">${which==='history'?'研究历史':'核对证据'}</h2></div><button type="button" data-action="drawer-close" class="icon-only" aria-label="关闭">${icon('close',20)}</button></header><div class="drawer-body">${content}</div>`;
 el.dataset.pageKey=key;
 el.querySelector('.drawer-body').scrollTop=last;
 if(el.open&&selection){
  const saved=['drawer-title','history-query','history-title-input'].includes(selection.id)?document.getElementById(selection.id):
    selection.action?Array.from(el.querySelectorAll('button')).find(b=>b.dataset.action===selection.action&&b.dataset.v===selection.value):null;
  const target=saved&&!saved.disabled?saved:$('#drawer-title');
  target?.focus({preventScroll:true});
  if(target===saved&&selection.range)saved.setSelectionRange?.(...selection.range);
 }
}
