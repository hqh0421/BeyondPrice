'use strict';
window.MakeAIResearch=function(){
 const t=window.BPDisplay.tr, endpoint='/api/v1/ai-research';
 const ticker=/^(?:\d{6}\.(?:SH|SZ)|BTC-USDT)$/;
 let current=null, profileCache=null, profilePending=null;
 const states=new Map();
 const el=(tag,value,css)=>{const n=document.createElement(tag);if(value!=null)n.textContent=String(value);if(css)n.className=css;return n;};
 const button=(value,css='outline')=>{const n=el('button',value,css);n.type='button';return n;};
 const fail=code=>Object.assign(Error('research'),{code});
 const ready=p=>p.key_configured===true||p.credential==='none';
 async function request(url,body){
  const init={mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(body?45000:10000)};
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
 function message(e){
  const code=e?.code;
  if(code&&/MODEL.*(?:NOT_CONFIGURED|INVALID|MISSING|UNAVAILABLE)|PROFILE/.test(code))return t('无法调用所选模型。请检查模型配置和凭据，之后再试。','The selected model could not be called. Check model settings and try again.');
  if(code&&/EVIDENCE|NO_DATA/.test(code))return t('没有取得这只标的可核对的公开依据，未生成报告。','No verifiable public evidence was available for this instrument. No report was generated.');
  if(code&&/LIMIT|BUSY/.test(code))return t('研究暂时繁忙，请稍后再试。','Research is busy. Please try again later.');
  return t('未获得可核对的报告。之前的研究仍可查看。','No verifiable report was returned. Earlier reports remain available.');
 }
 function report(row){
  const turn=el('article',null,'bp-research-turn');
  const question=el('div',null,'bp-chat-user');
  question.append(el('p',row.question));turn.append(question);
  const d=el('div',null,'bp-research-report');
  const when=typeof row.created_at==='string'?window.BPDisplay.time(row.created_at):'';
  d.append(el('p',[t('AI 研究员','Research assistant'),row.symbol,row.model,when].filter(v=>typeof v==='string'&&v).join(' · '),'bp-chat-response-meta'));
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
    const facts=[e.source,e.as_of,e.kind].filter(v=>typeof v==='string'&&v);
    if(facts.length)item.append(el('small',facts.join(' · '),'sub'));
    list.append(item);
   }
   ev.append(list);d.append(ev);
  }
  turn.append(d);return turn;
 }
 function history(s){
  s.history.replaceChildren();
  const records=s.items.filter(row=>row.id!==s.latest?.id).slice(0,15).reverse();
  const emptyState=!records.length&&!s.latest&&!s.pendingQuestion;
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
   for(const row of records)archived.append(report(row));
   s.history.append(archived);
  }
  if(s.latest)s.history.append(report(s.latest));
  if(s.pendingQuestion){
   const pending=el('article',null,'bp-research-turn');
   pending.append(el('p',s.pendingQuestion,'bp-chat-user'),el('p',t('正在读取公开依据并生成…','Fetching public evidence and generating…'),'sub'));
   s.history.append(pending);
  }
 }
 async function loadHistory(s,force=false){
  if(s.historyPending||(s.loaded&&!force))return;
  s.historyPending=true;
  try{
   const r=await request(endpoint+'?symbol='+encodeURIComponent(s.symbol));
   if(!Array.isArray(r?.items))throw fail('INVALID_RESPONSE');
   s.items=r.items.filter(row=>normalized(row,s.symbol));s.loaded=true;s.errorHistory=false;
  }catch{s.errorHistory=true;}
  finally{s.historyPending=false;history(s);}
 }
 function controls(s){
  const available=!!s.picker.value, loading=s.profileState==='loading', failed=s.profileState==='failed';
  s.picker.disabled=s.busy||!available;
  s.modelChoice.hidden=!available;
  s.setup.hidden=available||loading||failed;
  s.reload.hidden=!failed;
  s.consentLabel.hidden=!s.symbol||!available;
  s.send.disabled=s.busy||!s.symbol||!s.picker.value||!s.consent.checked;
  s.consent.disabled=s.busy||!s.symbol||!s.picker.value;
  s.reload.disabled=s.busy;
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
   }else{
    s.modelNotice.textContent='';
   }
   if(s.picker.value!==prior)s.consent.checked=false;
  }catch{
   s.profileState='failed';s.picker.replaceChildren();s.consent.checked=false;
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
  question.placeholder=t('例如：这个标的最新报价是多少？报价是什么时候的？','For example: What is the latest reported price, and how recent is that quote?');
  const pLabel=el('label',t('使用模型','Model profile'),'bp-chat-sr'),picker=el('select');
  pLabel.htmlFor=picker.id='bp-research-model';
  const modelChoice=el('span',null,'bp-chat-model-choice');
  modelChoice.append(pLabel,picker);
  const reload=button(t('重试加载模型','Retry model list'),'bp-chat-utility');
  const setup=button(t('配置模型','Set up model'),'bp-chat-setup');setup.hidden=true;
  setup.addEventListener('click',()=>{document.querySelector('#rail [data-page="preferences"]')?.click();document.querySelector('[data-settings-tab="models"]')?.click();});
  const modelNotice=el('p',t('正在读取模型配置…','Loading model profiles…'),'sub');
  modelNotice.setAttribute('role','status');
  const consentLabel=el('label',null,'bp-chat-consent'),consent=el('input');consent.type='checkbox';
  consentLabel.append(consent,el('span',t('同意将本次问题与标的公开资料发送给所选模型','Allow this question and public instrument data to be sent to the selected model')));
  const privacy=el('details',null,'bp-chat-privacy');
  privacy.append(el('summary',t('发送范围','What gets sent')),el('p',t('只发送本次问题和所选标的的公开依据。不会发送账户、持仓、笔记或历史会话。请勿在问题中输入密钥或私人信息。','Only this question and the selected instrument’s public evidence are sent. Accounts, holdings, notes and prior conversations stay private. Do not type secrets or personal details.')));
  const send=el('button',t('发送','Send'),'primary');send.type='submit';send.setAttribute('form',form.id);
  const status=el('p',null,'sub');status.setAttribute('role','status');
  const area=el('div',null,'bp-chat-transcript'),bar=el('div',null,'bp-chat-bar'),instrumentSlot=el('div',null,'bp-chat-target');
  const s={symbol,section,instrumentSlot,history:area,question,picker,reload,setup,modelChoice,modelNotice,consent,consentLabel,send,status,profileState:'loading',items:[],loaded:false,busy:false};
  const modelSlot=el('div',null,'bp-chat-model-slot');modelSlot.append(modelChoice,setup,reload);
  bar.append(instrumentSlot,modelSlot,send);
  const foot=el('div',null,'bp-chat-foot');
  const permissions=el('div',null,'bp-chat-permissions');permissions.append(consentLabel,privacy);
  foot.append(modelNotice,permissions,status);
  form.append(qLabel,question);
  const entry=el('div',null,'bp-chat-entry');entry.append(form,bar);composer.append(entry,foot);
  section.append(area,composer);
  consent.addEventListener('change',()=>controls(s));
  picker.addEventListener('change',()=>{consent.checked=false;controls(s);});
  reload.addEventListener('click',()=>{void profiles(s,true);if(s.symbol)void loadHistory(s,true);});
  form.addEventListener('submit',async e=>{
   e.preventDefault();
   if(current!==s||!section.isConnected||!s.symbol||s.busy||!consent.checked||!picker.value)return;
   const value=question.value.trim();
   if(!value){status.textContent=t('请先输入研究问题。','Enter a research question first.');question.focus();return;}
   s.busy=true;s.pendingQuestion=value;question.readOnly=true;controls(s);history(s);
   status.textContent=t('正在读取公开依据并生成…','Fetching public evidence and generating…');
   try{
    const r=await request(endpoint,{symbol:s.symbol,question:value,profile_id:picker.value});
    if(!normalized(r?.item,s.symbol))throw fail('INVALID_RESPONSE');
    s.latest=r.item;s.pendingQuestion='';question.value='';consent.checked=false;
    status.textContent=t('本次研究已保存，不构成投资建议。','This research was saved. It is not investment advice.');
    history(s);void loadHistory(s,true);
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
  if(!host){current=null;return;}
  symbol=ticker.test(symbol??'')?symbol:'';
  let s=states.get(symbol);
  if(!s){
   s=create(symbol);states.set(symbol,s);
   if(states.size>24)for(const [key,value] of states)if(value!==s&&!value.busy){states.delete(key);break;}
   void profiles(s,true);if(s.symbol)void loadHistory(s);else history(s);
  }else if(s.refreshProfiles&&!s.busy){s.refreshProfiles=false;void profiles(s,true);}
  const unscoped=states.get('');
  if(symbol&&unscoped?.question.value&&!s.question.value){
   s.question.value=unscoped.question.value;unscoped.question.value='';
  }
  if(instrument){if(name)instrument.title=name;s.instrumentSlot.replaceChildren(instrument);}
  host.append(s.section);current=s;
 }};
};
