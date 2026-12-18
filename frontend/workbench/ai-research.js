'use strict';
window.MakeAIResearch=function(){
 const t=window.BPDisplay.tr, endpoint='/api/v1/ai-research';
 const ticker=/^(?:\d{6}\.(?:SH|SZ)|BTC-USDT)$/;
 const persistedId=/^[a-f0-9]{32}$/;
 let current=null, profileCache=null, profilePending=null, historyDrawer=null, historySelection=null;
 const states=new Map();
 const el=(tag,value,css)=>{const n=document.createElement(tag);if(value!=null)n.textContent=String(value);if(css)n.className=css;return n;};
 const button=(value,css='outline')=>{const n=el('button',value,css);n.type='button';return n;};
 const fail=code=>Object.assign(Error('research'),{code});
 const ready=p=>p.key_configured===true||p.credential==='none';
 async function request(url,body){
  const timeout=body&&url===endpoint?70000:body?12000:10000;
  const init={mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(timeout)};
  if(body)Object.assign(init,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const r=await fetch(url,init);
  let payload;
  try{payload=await r.json();}catch{throw fail('INVALID_RESPONSE');}
  if(!r.ok)throw fail(payload?.error?.code??payload?.code??'UNAVAILABLE');
  return payload;
 }
 function meta(force=false){
  if(profilePending)return profilePending;
  if(profileCache&&!force)return Promise.resolve(profileCache);
  profilePending=request('/api/v1/models/settings').then(m=>{
   if(!Array.isArray(m?.profiles))throw fail('INVALID_RESPONSE');
   const profiles=m.profiles.filter(p=>typeof p?.id==='string'&&typeof p.model==='string');
   return profileCache={profiles,defaultId:m.default_id};
  }).finally(()=>{profilePending=null;});
  return profilePending;
 }
 function normalized(row,symbol){
  return row?.symbol===symbol&&typeof row.id==='string'&&typeof row.answer==='string'&&typeof row.question==='string'&&Array.isArray(row.evidence);
 }
 function subjects(payload,symbol){
  const list=Array.isArray(payload?.symbols)?payload.symbols:[symbol];
  if(!ticker.test(symbol??'')||!list.includes(symbol)||list.length<1||list.length>3||!list.every(code=>ticker.test(code)))throw fail('INVALID_RESPONSE');
  return [...new Set(list)];
 }
 function intentOptions(s,rows,value){
  s.subjectChoice.replaceChildren();
  for(const row of (Array.isArray(rows)?rows:[]).slice(0,8)){
   if(!ticker.test(row?.symbol??''))continue;
   const label=[typeof row.name==='string'?row.name:'',row.symbol].filter(Boolean).join(' · ');
   const pick=button(label,'bp-chat-utility');
   pick.addEventListener('click',()=>{
    if(current!==s||s.busy||s.question.value.trim()!==value)return;
    s.subjectOverride={symbol:row.symbol,value,label};
    s.subjectChoice.replaceChildren();
    s.status.textContent=t('已选 '+label+'，点击发送开始研究。','Selected '+label+'. Send to start research.');
    s.question.focus();
   });
   s.subjectChoice.append(pick);
  }
 }
 function message(e){
  const code=e?.code;
  if(code&&/MODEL.*(?:NOT_CONFIGURED|INVALID|MISSING|UNAVAILABLE)|PROFILE/.test(code))return t('无法调用所选模型。请检查模型配置和凭据，之后再试。','The selected model could not be called. Check model settings and try again.');
  if(code&&/EVIDENCE|NO_DATA/.test(code))return t('没有取得所需的公开依据，未生成报告。','No verifiable public evidence was available. No report was generated.');
  if(code&&/LIMIT|BUSY/.test(code))return t('研究暂时繁忙，请稍后再试。','Research is busy. Please try again later.');
  return t('未获得可核对的报告。之前的研究仍可查看。','No verifiable report was returned. Earlier reports remain available.');
 }
 function traceLabel(item){
  const [tool,symbol,state]=item.split(':');
  const actions={
   a_quote:['A 股报价','A-share quote'],a_daily:['A 股日线','A-share daily bars'],
   a_income:['年度利润表','Annual income'],a_balance:['年度资产负债表','Annual balance sheet'],a_cash:['年度现金流量表','Annual cash flow'],
   a_income_quarterly:['季度利润表','Quarterly income'],a_balance_quarterly:['季度资产负债表','Quarterly balance sheet'],a_cash_quarterly:['季度现金流量表','Quarterly cash flow'],
   a_notices:['公告标题','Filing titles'],a_stock_news:['资讯标题','News titles'],a_dragon_tiger:['龙虎榜','Trading billboard'],
   btc_ticker:['BTC 现货报价','BTC spot quote'],btc_spot:['BTC 现货小时线','BTC spot hourly bars'],btc_derivatives:['BTC 永续合约数据','BTC perpetual metrics']
  };
  const statuses={ok:['已取得证据','Evidence found'],unavailable:['来源暂不可用','Source unavailable'],no_evidence:['没有可用证据','No usable evidence'],budget:['已达查询上限','Query budget reached'],provider_unavailable:['来源暂不可用','Source unavailable']};
  return ticker.test(symbol??'')&&actions[tool]&&statuses[state]?[symbol,t(...actions[tool]),t(...statuses[state])].join(' · '):'';
 }
 const savedTime=row=>typeof row.review_saved_at==='string'&&Number.isFinite(Date.parse(row.review_saved_at))?row.review_saved_at:null;
 function updateReviewButton(button,s,row){
  const state=s.reviewEdits.get(row.id), saved=state?state.at!==null:!!savedTime(row);
  button.disabled=s.reviewPending.has(row.id);
  button.setAttribute('aria-pressed',String(saved));
  button.textContent=saved?t('取消保存复盘','Remove from saved reviews'):t('保存复盘','Save review');
  if(saved)button.title=t('仅取消保存标记，不会删除原报告','Removes the saved mark without deleting the report');
  else button.removeAttribute('title');
 }
 function paintReview(s,row,notice){
  const turn=[...s.history.querySelectorAll('[data-research-id]')].find(n=>n.dataset.researchId===row.id);
  const button=turn?.querySelector('[data-review-toggle]');
  if(button)updateReviewButton(button,s,row);
  const status=turn?.querySelector('[data-review-status]');
  if(notice&&status)status.textContent=notice;
 }
 async function changeReview(s,row){
  if(current!==s||!s.section.isConnected||!persistedId.test(row.id)||s.reviewPending.has(row.id))return;
  const before=s.reviewEdits.get(row.id), saved=before?before.at!==null:!!savedTime(row);
  const action=saved?'unmark':'save';
  s.reviewPending.add(row.id);paintReview(s,row,'');
  let notice;
  try{
   const r=await request(endpoint+'/review',{id:row.id,action}),item=r?.item;
   const at=normalized(item,row.symbol)&&item.id===row.id?savedTime(item):null;
   if(!normalized(item,row.symbol)||item.id!==row.id||(action==='save'?!at:item.review_saved_at!==null))throw fail('INVALID_RESPONSE');
   s.reviewEdits.set(row.id,{at,revision:++s.reviewRevision});
   notice=action==='save'?t('已保存报告和引用依据。','Report and cited evidence saved.'):t('已取消保存，原报告仍在历史。','Saved mark removed; the report remains in history.');
  }catch{notice=t('未能确认保存状态，请稍后重试。','Could not confirm save status. Please try again.');}
  finally{s.reviewPending.delete(row.id);paintReview(s,row,notice);}
 }
 function report(s,row){
  const turn=el('article',null,'bp-research-turn');turn.dataset.researchId=row.id;turn.tabIndex=-1;
  const question=el('div',null,'bp-chat-user');
  question.append(el('p',row.question));turn.append(question);
  const d=el('div',null,'bp-research-report');
  const when=typeof row.created_at==='string'?window.BPDisplay.time(row.created_at):'';
  const scope=row.symbol==='EDUCATION'?t('投资知识 · 不针对标的','Investor education · no instrument'):Array.isArray(row.symbols)?row.symbols.filter(v=>ticker.test(v)).join(' / ')||row.symbol:row.symbol;
  d.append(el('p',[t('AI 研究员','Research assistant'),scope,row.model,when].filter(v=>typeof v==='string'&&v).join(' · '),'bp-chat-response-meta'));
  const answer=el('div',null,'bp-research-answer');
  for(const line of row.answer.split(/\r?\n/).slice(0,180))if(line.trim())answer.append(el('p',line));
  d.append(answer);
  if(row.evidence.length){
   const ev=el('details',null,'bp-research-evidence');
   ev.append(el('summary',t('查看引用依据','View cited evidence')));
   const list=el('ul');
   for(const e of row.evidence.slice(0,20)){
    if(!e||typeof e!=='object'||typeof e.id!=='string'||typeof e.label!=='string')continue;
    const item=el('li');
    item.append(el('b','['+e.id+'] '+e.label));
    if(typeof e.value==='string'||typeof e.value==='number')item.append(el('p',e.value));
    const facts=[ticker.test(e.symbol??'')?e.symbol:'',e.source,e.as_of,e.kind].filter(v=>typeof v==='string'&&v);
    if(facts.length)item.append(el('small',facts.join(' · '),'sub'));
    list.append(item);
   }
   ev.append(list);d.append(ev);
  }
  const trace=Array.isArray(row.tool_trace)?row.tool_trace.filter(v=>typeof v==='string').slice(0,24).map(traceLabel).filter(Boolean):[];
  if(trace.length){
   const steps=el('details',null,'bp-research-evidence');
   steps.append(el('summary',t('公开数据查询','Public data lookups')));
   const list=el('ul');
   for(const item of trace)list.append(el('li',item));
   steps.append(list);d.append(steps);
  }
  if(persistedId.test(row.id)){
   const actions=el('div',null,'bp-chat-review-action');
   const review=button(null,'bp-chat-review-button');review.dataset.reviewToggle='';
   updateReviewButton(review,s,row);
   const status=el('small',null,'sub');status.dataset.reviewStatus='';status.setAttribute('role','status');
   review.addEventListener('click',()=>void changeReview(s,row));
   actions.append(review,status);d.append(actions);
  }
  turn.append(d);return turn;
 }
 function history(s){
  const focusedId=s.history.contains(document.activeElement)?document.activeElement.dataset.researchId:null;
  s.history.replaceChildren();
  const earlier=s.items.filter(row=>row.id!==s.latest?.id);
  if(s.selectedReport&&s.selectedReport.id!==s.latest?.id&&!earlier.some(row=>row.id===s.selectedReport.id))earlier.push(s.selectedReport);
  const records=earlier.slice(0,15);
  const target=(historySelection?.symbol===s.symbol?earlier.find(row=>row.id===historySelection.id):null)||s.selectedReport;
  if(target&&target.id!==s.latest?.id&&!records.some(row=>row.id===target.id))records.push(target);
  records.reverse();
  const emptyState=!records.length&&!s.latest&&!s.educationReport&&!s.pendingQuestion;
  s.section.classList.toggle('bp-chat-welcome',emptyState);
  if(emptyState){
   const empty=el('div',null,'bp-chat-empty');
   empty.append(el('small',t('投研工作台','Research desk'),'bp-chat-kicker'),el('h1',t('今天想研究什么？','What would you like to research?')),el('p',t('从一个问题出发，用公开数据核对你的判断。', 'Start with a question. Test your view against public evidence.')));
   s.history.append(empty);
  }
  if(s.errorHistory)s.history.append(el('p',t('暂时无法读取本机历史。','Local history is temporarily unavailable.'),'sub'));
  if(records.length){
   const archived=el('div',null,'bp-research-sessions');
   archived.append(el('p',t('本标的历史研究 · 每条独立生成','Earlier research for this instrument · independent requests'),'bp-chat-response-meta'));
   for(const row of records)archived.append(report(s,row));
   s.history.append(archived);
  }
  if(s.latest)s.history.append(report(s,s.latest));
  if(s.educationReport)s.history.append(report(s,s.educationReport));
  if(s.pendingQuestion){
   const pending=el('article',null,'bp-research-turn');
   pending.append(el('p',s.pendingQuestion,'bp-chat-user'),el('p',t('正在读取公开依据并生成…','Fetching public evidence and generating…'),'sub'));
   s.history.append(pending);
  }
  if(focusedId&&current===s)[...s.history.querySelectorAll('[data-research-id]')].find(n=>n.dataset.researchId===focusedId)?.focus({preventScroll:true});
  revealHistory(s);
 }
 function revealHistory(s){
  if(current!==s||!s.section.isConnected||historySelection?.symbol!==s.symbol)return;
  const item=[...s.history.querySelectorAll('[data-research-id]')].find(n=>n.dataset.researchId===historySelection.id);
  if(!item)return;
  historySelection=null;
  requestAnimationFrame(()=>{if(!item.isConnected||current!==s)return;item.focus({preventScroll:true});item.scrollIntoView({block:'nearest'});});
 }
 function openHistory(s,trigger){
  historyDrawer??=window.MakeResearchHistory?.({onSelect:row=>{
   if(!row||!(ticker.test(row.symbol)||row.symbol==='EDUCATION')||!normalized(row,row.symbol))return;
   if(row.symbol==='EDUCATION'&&current){
    const active=current;active.educationReport=row;history(active);
    const item=[...active.history.querySelectorAll('[data-research-id]')].find(n=>n.dataset.researchId===row.id);
    item?.focus({preventScroll:true});item?.scrollIntoView({block:'nearest'});
    return;
   }
   historySelection={symbol:row.symbol,id:row.id,row};
   if(current?.symbol===row.symbol){current.selectedReport=row;history(current);}
   else document.dispatchEvent(new CustomEvent('bp:research-select-history',{detail:{symbol:row.symbol,id:row.id}}));
  }});
  if(historyDrawer){s.section.append(historyDrawer.node);historyDrawer.open(trigger);}
 }
 async function loadHistory(s,force=false){
  if(s.historyPending||(s.loaded&&!force))return;
  s.historyPending=true;
  const revision=s.reviewRevision;
  try{
   const r=await request(endpoint+'?symbol='+encodeURIComponent(s.symbol));
   if(!Array.isArray(r?.items))throw fail('INVALID_RESPONSE');
   s.items=r.items.filter(row=>normalized(row,s.symbol));s.loaded=true;s.errorHistory=false;
   for(const row of s.items){
    const edit=s.reviewEdits.get(row.id);
    if(edit&&edit.revision<=revision&&!s.reviewPending.has(row.id)){
     if(s.latest?.id===row.id)s.latest={...s.latest,review_saved_at:row.review_saved_at};
     if(s.selectedReport?.id===row.id)s.selectedReport={...s.selectedReport,review_saved_at:row.review_saved_at};
     s.reviewEdits.delete(row.id);
    }
   }
  }catch{s.errorHistory=true;}
  finally{s.historyPending=false;history(s);}
 }
 function controls(s){
  const available=!!s.picker.value, loading=s.profileState==='loading', failed=s.profileState==='failed';
  s.picker.disabled=s.busy||!available;
  s.modelChoice.hidden=!available;
  s.setup.hidden=available||loading||failed;
  s.reload.hidden=!failed;
  s.send.disabled=s.busy||loading||!available||!s.question.value.trim();
  s.send.textContent=s.busy?t('研究中…','Researching…'):t('发送','Send');
  s.reload.disabled=s.busy;
  s.voice?.setBusy(s.busy);
 }
 async function profiles(s,force=false){
  s.profileState='loading';controls(s);s.reload.disabled=true;
  try{
   const m=await meta(force);
   const prior=s.picker.value;
   const available=m.profiles.filter(ready);
   const choices=available.map(p=>{const n=el('option',[p.label,p.model].filter((v,i,a)=>typeof v==='string'&&v&&a.indexOf(v)===i).join(' · '));n.value=p.id;return n;});
   s.picker.replaceChildren(...choices);
   s.profileState='loaded';
   if(choices.length){
    s.picker.value=available.some(p=>p.id===prior)?prior:available.some(p=>p.id===m.defaultId)?m.defaultId:available[0].id;
    s.modelNotice.textContent='';
   }else s.modelNotice.textContent='';
  }catch{
   s.profileState='failed';s.picker.replaceChildren();
   s.modelNotice.textContent=t('暂时无法读取模型配置。','Model profiles are temporarily unavailable.');
  }finally{controls(s);}
 }
 function create(symbol){
  const section=el('section',null,'bp-ai-research');
  section.setAttribute('aria-label',t('AI 投研','AI research'));
  const composer=el('div',null,'bp-chat-composer'),form=el('form');
  form.id='bp-chat-question-form';
  const qLabel=el('label',t('研究问题','Research question'),'bp-chat-sr'),question=el('textarea');
  qLabel.htmlFor=question.id='bp-research-question';question.maxLength=500;question.rows=2;
  question.placeholder=t('例如：最新报价多少？数据是什么时候的？','For example: What is the latest reported price, and how recent is that quote?');
  const pLabel=el('label',t('使用模型','Model profile'),'bp-chat-sr'),picker=el('select');
  pLabel.htmlFor=picker.id='bp-research-model';
  const modelChoice=el('span',null,'bp-chat-model-choice');
  modelChoice.append(pLabel,picker);
  const reload=button(t('重试加载模型','Retry model list'),'bp-chat-utility');
  const setup=button(t('配置模型','Set up model'),'bp-chat-setup');setup.hidden=true;
  setup.addEventListener('click',()=>{document.querySelector('#rail [data-page="preferences"]')?.click();document.querySelector('[data-settings-tab="models"]')?.click();});
  const modelNotice=el('p',t('正在读取模型配置…','Loading model profiles…'),'sub');
  modelNotice.setAttribute('role','status');
  const send=el('button',t('发送','Send'),'primary');send.type='submit';send.setAttribute('form',form.id);send.setAttribute('aria-keyshortcuts','Control+Enter Meta+Enter');
  const status=el('p',null,'sub');status.setAttribute('role','status');
  const area=el('div',null,'bp-chat-transcript'),bar=el('div',null,'bp-chat-bar'),instrumentSlot=el('div',null,'bp-chat-target');
  const subjectChoice=el('div',null,'bp-chat-subject-choice');
  const s={symbol,section,instrumentSlot,history:area,question,picker,reload,setup,modelChoice,modelNotice,send,status,subjectChoice,profileState:'loading',items:[],loaded:false,busy:false,reviewPending:new Set(),reviewEdits:new Map(),reviewRevision:0};
  const modelSlot=el('div',null,'bp-chat-model-slot');modelSlot.append(modelChoice,setup,reload);
  const tools=window.MakeResearchTools?.({question});s.tools=tools;
  if(tools?.node){const quick=el('div',null,'bp-chat-quick-tools');quick.append(tools.node);bar.append(quick);bar.classList.add('bp-chat-bar-with-tools');}
  const sendActions=el('div',null,'bp-chat-send-actions');
  s.voice=window.MakeResearchVoice?.({question});
  if(s.voice?.node)sendActions.append(s.voice.node);
  sendActions.append(send);
  bar.append(instrumentSlot,modelSlot,sendActions);
  const foot=el('div',null,'bp-chat-foot');
  foot.append(el('p',t('发送问题与标的公开证据，不发送附件或账户信息。','Send the question and public instrument evidence, not attachments or account details.'),'bp-chat-privacy'),modelNotice,status,subjectChoice);
  form.append(qLabel,question);
  const entry=el('div',null,'bp-chat-entry');entry.append(form);
  tools?.bindDropTarget?.(entry);
  if(tools?.tray)entry.append(tools.tray);
  entry.append(bar);composer.append(entry,foot);

  const actions=el('div',null,'bp-chat-actions');
  if(window.MakeResearchHistory){
   const historyButton=button(null,'bp-chat-history-trigger');
   const icon=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(icon.namespaceURI,'path');
   icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');
   path.setAttribute('d','M3 11a9 9 0 1 1 2.6 7.3M3 4v7h7m2-4v5l3 2');
   icon.append(path);historyButton.append(icon,el('span',t('历史对话','History')));
   historyButton.setAttribute('aria-haspopup','dialog');actions.append(historyButton);
   historyButton.addEventListener('click',()=>openHistory(s,historyButton));
  }

  section.append(actions,area,composer);
  question.addEventListener('input',()=>{s.subjectOverride=null;subjectChoice.replaceChildren();status.textContent='';controls(s);});
  picker.addEventListener('change',()=>controls(s));
  reload.addEventListener('click',()=>{void profiles(s,true);if(s.symbol)void loadHistory(s,true);});
  const canSend=()=>current===s&&section.isConnected&&!s.busy&&s.profileState==='loaded'&&picker.value&&question.value.trim();
  question.addEventListener('keydown',e=>{if(!e.isComposing&&e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();form.requestSubmit();}});
  form.addEventListener('submit',async e=>{
   e.preventDefault();
   if(!canSend())return;
   const profile=profileCache?.profiles.find(p=>p.id===picker.value);
   if(!profile||!ready(profile))return;
   const value=question.value.trim(), override=s.subjectOverride;
   s.busy=true;question.readOnly=true;subjectChoice.replaceChildren();
   status.textContent=t('正在识别研究范围…','Identifying research scope…');controls(s);
   try{
    const result=override?.value===value?{status:'resolved',symbol:override.symbol,symbols:[override.symbol]}:
     await request(endpoint+'/intent',{question:value,hint:ticker.test(s.symbol)?s.symbol:null});
    if(current!==s||!section.isConnected||question.value.trim()!==value||picker.value!==profile.id||!profileCache?.profiles.some(p=>p.id===profile.id&&ready(p))){
     status.textContent=t('未发送；研究范围或模型已变更。','Not sent. The research scope or model changed.');return;
    }
    if(result.status==='ambiguous'){
     status.textContent=result.reason==='asset_limit'?t('一次最多研究三个标的。如果用了简称，改用准确代码可以减少歧义。','Up to three instruments per question. Exact tickers can avoid ambiguous names.'):
      t('匹配到多个可能的标的，请选一个再发。','More than one instrument matched. Choose one before sending.');
     intentOptions(s,result.candidates,value);return;
    }
    if(result.status==='unresolved'){
     status.textContent=t('未识别到研究标的。请选择标的，或在问题里写明名称或代码。','No instrument matched. Select one, or include its name or ticker in the question.');
     const pick=button(t('手动选择标的','Select instrument'),'bp-chat-utility');
     pick.addEventListener('click',()=>{const menu=instrumentSlot.querySelector('details');if(menu){menu.open=true;menu.querySelector('input,button,summary')?.focus();}});
     subjectChoice.append(pick);return;
    }
    if(result.status!=='resolved'&&result.status!=='education')throw fail('INVALID_RESPONSE');
    const symbol=result.status==='education'?'EDUCATION':result.symbol;
    const symbols=result.status==='education'?[]:subjects(result,symbol);
    s.pendingQuestion=value;
    status.textContent=symbol==='EDUCATION'?t('投教问题 · 不发送标的证据','Investor education · no instrument evidence'):t('研究范围：'+symbols.join(' / '),'Scope: '+symbols.join(' / '));
    history(s);
    const r=await request(endpoint,{symbol,symbols,question:value,profile_id:profile.id});
    if(!normalized(r?.item,symbol))throw fail('INVALID_RESPONSE');
    s.pendingQuestion='';question.value='';s.subjectOverride=null;
    const row={...r.item,symbols:Array.isArray(r.item.symbols)?r.item.symbols:symbols};
    if(symbol==='EDUCATION')s.educationReport=row;
    else if(symbol===s.symbol){
     if(s.latest&&!s.items.some(x=>x.id===s.latest.id))s.items.unshift(s.latest);
     s.latest=row;void loadHistory(s,true);
    }else if(current===s&&section.isConnected){
     historySelection={symbol,id:row.id,row};
     document.dispatchEvent(new CustomEvent('bp:research-select-history',{detail:{symbol,id:row.id}}));
    }else{
     const other=states.get(symbol);
     if(other){other.latest=row;void loadHistory(other,true);}
    }
    status.textContent=t('本次研究已保存，不构成投资建议。','This research was saved. It is not investment advice.');
   }catch(err){
    status.textContent=message(err);
   }finally{s.busy=false;s.pendingQuestion='';question.readOnly=false;controls(s);history(s);}
  });
  controls(s);
  return s;
 }
 document.addEventListener('bp:model-profiles-changed',()=>{
  profileCache=null;
  for(const s of states.values())s.refreshProfiles=true;
 });
 return {mount(host,symbol,name,instrument){
  if(!host){current?.voice?.stop();current=null;return;}
  symbol=ticker.test(symbol??'')?symbol:'';
  let s=states.get(symbol);
  if(!s){
   s=create(symbol);states.set(symbol,s);
   if(states.size>24)for(const [key,value] of states)if(value!==s&&!value.busy){states.delete(key);break;}
   void profiles(s,true);if(s.symbol)void loadHistory(s);else history(s);
  }else if(s.refreshProfiles&&!s.busy){s.refreshProfiles=false;void profiles(s,true);}
  const unscoped=states.get('');
  if(symbol&&unscoped&&current===unscoped&&!s.question.value&&!historySelection){
   s.question.value=unscoped.question.value;unscoped.question.value='';
   unscoped.tools?.moveDraftTo?.(s.tools);
  }
  if(instrument){if(name)instrument.title=name;s.instrumentSlot.replaceChildren(instrument);}
  if(current&&current!==s)current.voice?.stop();
  s.name=name;host.append(s.section);current=s;controls(s);
  if(historySelection?.symbol===s.symbol){s.selectedReport=historySelection.row;history(s);}
 }};
};
