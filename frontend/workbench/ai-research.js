'use strict';
window.MakeAIResearch=function(){
 const t=window.BPDisplay.tr, endpoint='/api/v1/ai-research', studyEndpoint='/api/v1/research-studio';
 const ticker=/^(?:\d{6}\.(?:SH|SZ)|BTC-USDT)$/;
 const unscopedSymbol=symbol=>symbol==='EDUCATION'||symbol==='GENERAL';
 const persistedId=/^[a-f0-9]{32}$/;
 const entryStudyId=new URLSearchParams(location.search).get('research_draft');
 let studyLinkOpened=false;
 const pendingKey='beyondprice.research.pending-turn.v1';
 function readPending(){
  try{const id=localStorage.getItem(pendingKey);return persistedId.test(id??'')?id:null;}catch{return null;}
 }
 let pendingId=readPending();
 function rememberTurn(id){
  try{
   if(id===null)localStorage.removeItem(pendingKey);
   else localStorage.setItem(pendingKey,id);
   pendingId=id;
   return true;
  }catch{return false;}
 }
 let current=null, blank=null, profileCache=null, profilePending=null, historyDrawer=null, historySelection=null;
 const states=new Map();
 const el=(tag,value,css)=>{const n=document.createElement(tag);if(value!=null)n.textContent=String(value);if(css)n.className=css;return n;};
 const button=(value,css='outline')=>{const n=el('button',value,css);n.type='button';return n;};

 // Keep the semantic native select as non-visual state for the existing model
 // loader and compatibility hooks. The visible control is a keyboard-accessible
 // listbox with restrained, app-native styling, never an OS select popup.
 function researchChoice(select,label,kind){
  const wrap=el('div',null,'bp-research-choice bp-research-choice--'+kind);
  select.hidden=true;select.tabIndex=-1;select.setAttribute('aria-hidden','true');
  const trigger=button(null,'bp-research-choice-trigger');trigger.id=select.id+'-trigger';
  const value=el('span',null,'bp-research-choice-value');
  const chevron=el('span',null,'bp-research-choice-chevron');chevron.setAttribute('aria-hidden','true');
  trigger.append(value,chevron);trigger.setAttribute('aria-haspopup','listbox');trigger.setAttribute('aria-expanded','false');
  const list=el('div',null,'bp-research-choice-menu');list.id=select.id+'-menu';list.hidden=true;
  list.setAttribute('role','listbox');list.setAttribute('aria-label',label);trigger.setAttribute('aria-controls',list.id);
  wrap.append(select,trigger,list);
  let cleanup=null;
  const chosen=()=>[...select.options].find(o=>o.value===select.value);
  function close(focus=false){if(list.hidden)return;list.hidden=true;trigger.setAttribute('aria-expanded','false');cleanup?.abort();cleanup=null;if(focus&&!trigger.disabled)trigger.focus({preventScroll:true});}
  function sync(){const opt=chosen();const title=opt?.dataset.title||opt?.textContent||label;
   value.textContent=title;trigger.title=opt?.textContent||label;trigger.setAttribute('aria-label',label+'：'+title);trigger.disabled=select.disabled||!opt;
   if(trigger.disabled||wrap.hidden)close();
   if(!list.hidden)for(const item of list.querySelectorAll('[role=option]'))item.setAttribute('aria-selected',String(item.dataset.value===select.value));
  }
  function place(){if(list.hidden)return;const r=trigger.getBoundingClientRect(),vw=document.documentElement.clientWidth,vh=window.innerHeight;
   const preferred=kind==='model'?Math.max(280,r.width):238;
   const width=Math.min(preferred,Math.max(160,vw-20));list.style.width=width+'px';
   const left=Math.max(10,Math.min(r.left,vw-width-10));list.style.left=left+'px';
   const above=Math.max(0,r.top-14),below=Math.max(0,vh-r.bottom-14);
   const openUp=above>=Math.min(214,list.scrollHeight)||above>below;
   const max=Math.max(90,Math.min(360,openUp?above:below));list.style.maxHeight=max+'px';
   const height=list.getBoundingClientRect().height;list.style.top=Math.max(6,openUp?r.top-height-7:r.bottom+7)+'px';
  }
  function items(){return [...list.querySelectorAll('[role=option]')];}
  function choose(option){if(select.disabled||!option||option.disabled)return;select.value=option.value;select.dispatchEvent(new Event('change',{bubbles:true}));sync();close(true);}
  function open(direction=0){if(trigger.disabled)return;list.replaceChildren();
   for(const opt of select.options){if(opt.disabled)continue;const item=button(null,'bp-research-choice-option');item.setAttribute('role','option');item.tabIndex=-1;item.dataset.value=opt.value;item.setAttribute('aria-selected',String(opt.value===select.value));
    const text=el('span',null,'bp-research-choice-option-copy');text.append(el('span',opt.dataset.title||opt.textContent,'bp-research-choice-option-title'));
    if(opt.dataset.detail)text.append(el('span',opt.dataset.detail,'bp-research-choice-option-detail'));
    const check=el('span','✓','bp-research-choice-check');check.setAttribute('aria-hidden','true');item.append(text,check);item.addEventListener('click',()=>choose(opt));list.append(item);
   }
   if(!list.children.length)return;list.hidden=false;trigger.setAttribute('aria-expanded','true');place();
   cleanup?.abort();cleanup=new AbortController();const signal=cleanup.signal;
   document.addEventListener('pointerdown',e=>{if(!wrap.contains(e.target))close();},{capture:true,signal});
   window.addEventListener('resize',place,{signal});window.addEventListener('scroll',place,{capture:true,signal});
   const options=items(),selected=options.findIndex(n=>n.dataset.value===select.value);const idx=selected>=0?selected:direction<0?options.length-1:0;
   options[idx]?.focus({preventScroll:true});options[idx]?.scrollIntoView({block:'nearest'});
  }
  trigger.addEventListener('click',()=>list.hidden?open():close(true));
  trigger.addEventListener('keydown',e=>{if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();open(e.key==='ArrowUp'?-1:1);}});
  list.addEventListener('keydown',e=>{const options=items(),i=options.indexOf(document.activeElement);let next;
   if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close(true);return;}
   if(e.key==='ArrowDown')next=(i+1)%options.length;else if(e.key==='ArrowUp')next=(i-1+options.length)%options.length;else if(e.key==='Home')next=0;else if(e.key==='End')next=options.length-1;else return;
   e.preventDefault();options[next]?.focus({preventScroll:true});options[next]?.scrollIntoView({block:'nearest'});
  });
  wrap.addEventListener('focusout',e=>{if(!wrap.contains(e.relatedTarget))close();});
  select.addEventListener('change',sync);sync();return {node:wrap,sync,close};
 }

 const fail=code=>Object.assign(Error('research'),{code});
 const ready=p=>p.key_configured===true||p.credential==='none';
 async function request(url,body){
  const timeout=url===studyEndpoint?35000:body&&url===endpoint?(body.mode==='report'?135000:70000):url===endpoint+'/intent'?2400:body?12000:10000;
  const init={mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(timeout)};
  if(body)Object.assign(init,{method:'POST',headers:{'Content-Type':'application/json',...(url===studyEndpoint?{'X-BeyondPrice-Desktop':'1'}:{})},body:JSON.stringify(body)});
  const r=await fetch(url,init);
  let payload;
  try{payload=await r.json();}catch{throw fail('INVALID_RESPONSE');}
  if(!r.ok)throw fail(payload?.error?.code??payload?.code??'UNAVAILABLE');
  return payload;
 }
 async function streamResearch(payload,onPacket){
  const response=await fetch(endpoint+'/stream',{method:'POST',mode:'same-origin',credentials:'same-origin',
   cache:'no-store',redirect:'error',headers:{'Content-Type':'application/json','Accept':'application/x-ndjson'},
   body:JSON.stringify(payload),signal:AbortSignal.timeout(300000)});
  if(!response.ok){
   const err=await response.json().catch(()=>null);
   throw fail(err?.error?.code??err?.code??'UNAVAILABLE');
  }
  if(!response.body||!/^application\/x-ndjson(?:\s*;|$)/i.test(response.headers.get('Content-Type')??''))throw fail('INVALID_RESPONSE');
  const reader=response.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true});
  let buffer='',bytes=0;
  try{
   for(;;){
    const {value,done}=await reader.read();
    bytes+=value?.byteLength??0;
    if(bytes>2*1024*1024)throw fail('INVALID_RESPONSE');
    buffer+=decoder.decode(value,{stream:!done});
    let lineEnd;
    while((lineEnd=buffer.indexOf('\n'))!==-1){
     const line=buffer.slice(0,lineEnd).trim();buffer=buffer.slice(lineEnd+1);
     if(!line)continue;
     const packet=JSON.parse(line);
     if(packet?.type==='result')return packet;
     if(packet?.type==='error')throw fail(typeof packet.code==='string'?packet.code:'UNAVAILABLE');
     if(packet?.type==='status'||packet?.type==='delta')onPacket(packet);
    }
    if(done)throw fail('UNAVAILABLE');
   }
  }finally{
   void reader.cancel().catch(()=>{});
  }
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
 function evidenceLinks(e){
  if(['issuer_observation','public_macro','filed_fact','sec_quarterly_fact','sec_filing_index'].includes(e.kind)&&typeof e.url==='string'){
   try{
    const url=new URL(e.url);
    if(url.protocol==='https:'&&!url.username&&!url.password&&!url.port){
     return [[t('查看披露或指标来源','View filing or data source'),url.href]];
    }
   }catch{}
  }
  const variants={
   broad_usd:['Federal Reserve Board H.10','https://www.federalreserve.gov/releases/h10/current/','DTWEXBGS'],
   usd_cny:['Federal Reserve Board H.10','https://www.federalreserve.gov/releases/h10/current/','DEXCHUS'],
   us_real_10y:['U.S. Department of the Treasury','https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve',null],
  };
  const macro=e.kind==='official_macro_observation'&&Object.hasOwn(variants,e.symbol)?variants[e.symbol]:null;
  if(macro&&e.source===macro[0]&&(e.source_url===undefined||e.source_url===macro[1])){
   const links=[[t('查看官方发布页','Open official release page'),macro[1]]];
   if(macro[2])links.push([t('查看历史序列（FRED）','View historical series (FRED)'),'https://fred.stlouisfed.org/series/'+macro[2]]);
   return links;
  }
  if(['announcement_index','announcement_provider_interpretation'].includes(e.kind)&&
     typeof e.document_id==='string'&&/^[0-9]{1,24}$/.test(e.document_id)&&
     typeof e.as_of==='string'&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(e.as_of)&&
     e.source==='HiThink Financial-API'){
   const url='https://news.10jqka.com.cn/field/sn/'+e.as_of.replaceAll('-','')+'/'+e.document_id+'.shtml';
   if(e.source_url===url)return [[t('查看同花顺资料页（非发行方原件）','Open HiThink source page (not the issuer original)'),url]];
  }
  return [];
 }
 function normalized(row,symbol){
  return row?.symbol===symbol&&typeof row.id==='string'&&typeof row.answer==='string'&&typeof row.question==='string'&&Array.isArray(row.evidence);
 }
 function subjects(payload,symbol){
  const list=Array.isArray(payload?.symbols)?payload.symbols:[symbol];
  if(!ticker.test(symbol??'')||!list.includes(symbol)||list.length<1||list.length>3||!list.every(code=>ticker.test(code)))throw fail('INVALID_RESPONSE');
  return [...new Set(list)];
 }
 function message(e){
  const code=e?.code;
  if(code==='AI_RESEARCH_GATEWAY_ALREADY_RECORDED')return t('智枢已有本次请求记录，请先核对用量和结果，避免重复计费。','Zhishu has recorded this request. Check usage and results before resending to avoid duplicate charges.');
  if(code==='AI_RESEARCH_HARNESS_REQUIRED')return t('深度研报暂不可用，请选择标准研报。','Deep reports are unavailable. Choose a standard report.');
  if(code==='AI_RESEARCH_AGENT_BUDGET')return t('深研累计预算不足，已停止，不会自动追加调用。','Deep research budget exhausted. No extra calls were sent.');
  const modelState=typeof code==='string'?code.replace(/^AI_RESEARCH_MODEL_/,''):'';
  const modelIssues={
   TIMEOUT:t('等待模型回复超时。服务商仍可能记录用量；建议先核对再重发。','The model timed out. The provider may still record usage; check before resending.'),
   AUTH_FAILED:t('模型服务拒绝了认证。请在模型配置里检查密钥或权限。','The model service rejected authentication. Check the key or permissions in model settings.'),
   RATE_LIMITED:t('模型服务限流，建议稍后再试。','The model service is rate limited. Try again later.'),
   NOT_FOUND:t('服务未找到配置的模型 ID。','The service did not recognize the configured model ID.'),
   MISSING_KEY:t('当前模型没有可用密钥。','No usable key is configured for this model.'),
   ENDPOINT_ERROR:t('模型暂时无法回复，请在模型设置中检查连接。','The model could not reply. Check its connection in settings.'),
   UNREACHABLE:t('暂时连不上模型服务。','The model service is temporarily unreachable.'),
   BLOCKED:t('模型连接未通过安全检查，本次未发送。请核对模型地址或联系管理员。','The connection did not pass safety checks. Nothing was sent. Check the model address or contact your administrator.'),
   DNS_FAKE_IP:t('模型地址未通过网络安全检查，本次未发送。请检查模型连接设置。','The model address did not pass safety checks. Nothing was sent. Check model settings.'),
   DNS_UNAVAILABLE:t('暂时无法连接模型，本次未发送。请稍后再试或检查连接设置。','The model could not be reached. Nothing was sent. Try later or check connection settings.'),
   CONTEXT_INVALID:t('模型设置已变更，请重新选择模型。','Model settings changed. Select the model again.'),
   CONTEXT_INPUT_LIMIT:t('本次研究范围超出模型处理能力。未发送最终请求，请缩小问题范围或更换模型。','This research exceeds the model capacity. No final request was sent. Narrow the question or choose another model.'),
   CONTEXT_EXCEEDED:t('研究内容超出模型处理能力。请缩小问题范围或更换模型；未自动重试。','The model could not handle this much information. Narrow the question or choose another model. No retry was made.'),
   PROFILE_CHANGED:t('模型配置已变更；未发送最终生成请求。请重新选择模型或刷新配置。','The model configuration changed. No final generation request was sent. Select the model again or reload settings.'),
   BUSY:t('模型连接正在处理其他请求。','The model connection is busy with other requests.'),
   EMPTY_RESPONSE:t('模型服务返回了结果，但没有可显示的正文。建议先核对用量。','The service returned a result without visible text. Check usage before resending.'),
   TRUNCATED_RESPONSE:t('模型返回的正文不完整，未作为报告保存。建议先核对用量。','The reply was incomplete and was not saved as a report. Check usage before resending.'),
   UNSUPPORTED:t('模型服务返回了无法识别的格式，未作为报告保存。','The reply format was not supported, so it was not saved as a report.'),
   CLI_DISABLED:t('本机 CLI 模型未启用，本次未发送。原生运行需设置 BP_ENABLE_LOCAL_CLI_MODELS=1。','Local CLI models are disabled; nothing was sent. Native host runs require BP_ENABLE_LOCAL_CLI_MODELS=1.'),
   CLI_NOT_FOUND:t('未找到配置的本机 CLI 可执行文件，本次未发送。请检查安装或白名单路径。','The local CLI executable was not found; nothing was sent. Check your installation or allowed path.'),
  };
  if(typeof code==='string'&&code.startsWith('AI_RESEARCH_MODEL_')&&Object.hasOwn(modelIssues,modelState))return modelIssues[modelState];
  if(code==='AI_RESEARCH_TURN_UNCERTAIN')return t('无法确认模型是否已处理这次请求，未再调用模型。','The model may already have processed this request. It was not replayed.');
  if(e?.name==='TimeoutError'||e?.name==='TypeError')return t('连接中断，暂不能确认模型是否收到请求。先查看历史和用量，避免重复发送。','The connection was interrupted. Check history and usage before resending; the model may already have received the request.');
  if(code&&/MODEL.*(?:NOT_CONFIGURED|INVALID|MISSING|UNAVAILABLE)|PROFILE/.test(code))return t('没有收到可用的模型回复。问题已保留，未自动重试。','No usable model reply was received. Your question was kept and was not retried.');
  if(code==='AI_RESEARCH_INVALID_RESULT')return t('回复未达到研报核验要求，未保存。再次发送前请检查用量。','The reply did not meet report verification requirements and was not saved. Check usage before resending.');
  if(code==='AI_RESEARCH_DRAFT_SCOPE')return t('提问标的与选中的资料不一致。请切换或取消引用资料。','The question and selected sources are for different companies. Change or clear the selection.');
  if(code==='AI_RESEARCH_SEC_REQUIRED')return t('暂时无法取得该公司披露资料，请检查 SEC 数据源或选择已保存的研报资料。','Company filings are unavailable. Check the SEC data source or select saved report sources.');
  if(code&&/EVIDENCE|NO_DATA/.test(code))return t('没有取得所需的公开依据，未生成报告。','No verifiable public evidence was available. No report was generated.');
  if(code==='AI_RESEARCH_STORAGE_FULL')return t('研究记录空间不足或有请求尚未完成，本次未调用模型。','Research storage is full or a request is still pending. No model call was made.');
  if(code&&/LIMIT|BUSY/.test(code))return t('研究暂时繁忙，请稍后再试。','Research is busy. Please try again later.');
  return t('未获得可核对的报告。之前的研究仍可查看。','No verifiable report was returned. Earlier reports remain available.');
 }
 function traceLabel(item){
  if(item==='planner:direct')return t('快问 · 直接查询','Quick lookup');
  if(item==='agent:deep')return t('深度研究','Deep research');
  if(item.startsWith('sdk:'))return '';
  if(/^agent:round:/.test(item))return '';
  const stop=item.match(/^agent:stop:(coverage_ready|budget_or_tools_exhausted|round_budget_exhausted|unresolved_required_evidence)$/);
  if(stop){const labels={coverage_ready:t('证据覆盖达到要求','Coverage ready'),budget_or_tools_exhausted:t('已达查询上限或没有更多可用来源','Lookup limit reached or no further sources available'),round_budget_exhausted:t('达到最大轮次','Round cap reached'),unresolved_required_evidence:t('仍有未能补齐的证据','Unresolved evidence')};return t('结束 · ','Stop · ')+labels[stop[1]];}
  if(item==='mode:institutional_report')return t('深度研报','Deep report');
  if(item==='planner:model')return t('选择研究资料','Selecting research sources');
  if(item==='mode:tool_report')return t('模式 · 按问题取证','Mode · Question-driven research');
  if(item==='planner:single_source')return t('直接查找资料','Direct source lookup');
  if(item==='planner:unavailable')return t('暂无可用资料','No available sources');
  if(item==='planner:fallback')return t('查找可用资料','Finding available sources');
  if(item==='ledger:replan')return t('进一步核对资料','Follow-up source check');
  if(item==='ledger:fallback_gap')return t('补查关键资料','Checking missing evidence');
  if(item==='ledger:sufficient')return t('复核 · 无进一步补查','No further lookups');
  const [tool,symbol,state]=item.split(':');
  const actions={
   issuer_reference:['发行方披露快照','Issuer filing snapshot'],public_macro:['官方宏观观察','Official macro observations'],
   sec_financials:['SEC 年度合并财务','SEC annual financial statements'],sec_quarterly:['SEC 季度财务','SEC quarterly financials'],sec_filings:['SEC 公告索引','SEC filing index'],
   a_quote:['A 股报价','A-share quote'],a_daily:['A 股日线','A-share daily bars'],
   a_valuation:['估值快照','Valuation snapshot'],a_minute:['1分钟分时','1-min intraday'],
   a_money_flow:['主力资金流','Money flow'],a_dividend:['分红送转','Dividend history'],
   a_events:['业绩预告与解禁','Forecasts & unlocks'],a_sectors:['行业板块强弱','Sector strength'],
   cross_check:['双源报价核验','Cross-source quote check'],quant_engine:['量化指标测算','Quant metrics'],
   a_income:['年度利润表','Annual income'],a_balance:['年度资产负债表','Annual balance sheet'],a_cash:['年度现金流量表','Annual cash flow'],
   a_income_quarterly:['季度利润表','Quarterly income'],a_balance_quarterly:['季度资产负债表','Quarterly balance sheet'],a_cash_quarterly:['季度现金流量表','Quarterly cash flow'],
   a_notices:['公告索引','Filing index'],a_notice_detail:['公告详情（供应商解读）','Filing details (provider interpretation)'],a_stock_news:['资讯标题','News titles'],a_dragon_tiger:['龙虎榜','Trading billboard'],
   btc_ticker:['BTC 现货报价','BTC spot quote'],btc_spot:['BTC 现货小时线','BTC spot hourly bars'],btc_derivatives:['BTC 永续合约数据','BTC perpetual metrics'],
   macro_context:['公开宏观数据','Public macro data'],index_snapshot:['大盘指数快照','Market index snapshots'],sector_strength:['行业板块强弱','Sector strength']
  };
  const statuses={ok:['已取得证据','Evidence found'],mismatch:['存在偏差','Mismatch detected'],unavailable:['来源暂不可用','Source unavailable'],no_evidence:['没有可用证据','No usable evidence'],budget:['已达查询上限','Query budget reached'],provider_unavailable:['来源暂不可用','Source unavailable']};
  if(!actions[tool]||!statuses[state])return '';
  if(symbol==='GLOBAL'&&['macro_context','public_macro'].includes(tool)||symbol==='CN_A_INDEX'&&tool==='index_snapshot'||symbol==='CN_A'&&tool==='sector_strength')return [t(...actions[tool]),t(...statuses[state])].join(' · ');
  const structuredTool=['issuer_reference','sec_financials','sec_quarterly','sec_filings','public_macro'].includes(tool);
  return ticker.test(symbol??'')||structuredTool&&/^[A-Z][A-Z0-9.-]{0,12}$/.test(symbol??'')?[symbol,t(...actions[tool]),t(...statuses[state])].join(' · '):'';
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
 function appendInline(parent,text){
  const parts=String(text??'').split(/(\*\*[^*]+\*\*)/g);
  for(const part of parts){
   if(part.startsWith('**')&&part.endsWith('**')&&part.length>4)parent.append(el('strong',part.slice(2,-2)));
   else if(part)parent.append(document.createTextNode(part));
  }
 }
 const reviewWarning=()=>t('研报审核发现缺项，请核对章节与引用后使用。','Review found gaps. Check the report sections and citations.');
 function reportNotes(review){
  if(!review)return [];
  const notes=[t('研究草稿 · 未核验分部经营数据、同业估值、公司指引或市场一致预期。','Research draft · Segment data, peers, guidance and consensus are unverified.')];
  if(!review.aligned)notes.push(t('缺少同一来源、同一报告期的完整三张财务报表。','The three financial statements are not all available for the same period from one source.'));
  if(!review.bridge)notes.push(t('缺少可比较的连续年度利润表。','Comparable annual income statements are missing.'));
  if(review.missing_sections?.length)notes.push(t('请核对缺失章节 ','Check missing sections ')+review.missing_sections.join(t('、',', '))+t('。','.'));
  if(review.uncited_count)notes.push(t('含数字但未标明出处的行数 ','Lines with figures but no inline citation ')+review.uncited_count+t('，请核对行号 ',' · Check lines ')+review.uncited_numeric_lines.join(', ')+t('（最多列十二行）。',' (first twelve).'));
  return notes;
 }
 function bridgeTable(rows){
  if(!Array.isArray(rows)||!rows.length)return null;
  const fields=[
   ['revenue','营业收入','Revenue'],['revenue_yoy_pct','收入同比 %','Revenue YoY %'],
   ['op','营业利润','Operating profit'],['margin_pct','营业利润率 %','Operating margin %'],
   ['margin_change_pp','利润率变化（百分点）','Margin change (pp)'],
   ['op_change','营业利润变动','Operating profit change'],
   ['scale_effect','其中 · 收入规模影响','Revenue effect'],['margin_effect','其中 · 利润率影响','Margin effect'],
   ['parent_profit','归母净利润','Profit to parent'],['profit_yoy_pct','归母同比 %','Profit YoY %'],
   ['receivables','期末应收账款','Receivables'],['ocf','经营净现金流','Operating cash flow'],
   ['capex','购建长期资产支出','Cash capex'],['cash_after_capex','经营净现金流减上述支出','OCF less cash capex']
  ];
  const title=t('年度财务与营业利润变动拆解','Annual financials and operating profit bridge');
  const display=(key,value)=>{
   if(value==null)return '—';
   if(key.endsWith('_pct')||key.endsWith('_pp'))return value;
   // Convert exact CNY cents to 100m CNY; round half away from zero without floating point.
   const cents=BigInt(value.replace('.','')),sign=cents<0n?'-':'';
   const rounded=((cents<0n?-cents:cents)+50000000n)/100000000n;
   if(!rounded&&cents)return cents<0n?'(−0.01, 0)':'(0, 0.01)';
   return sign+(rounded/100n).toLocaleString('en-US')+'.'+String(rounded%100n).padStart(2,'0');
  };
  const head=[t('合并 · 亿元','CNY 100m'),...rows.map(r=>r.period.slice(0,4)+'A')];
  const body=fields.filter(([key])=>rows.some(r=>r[key]!=null)).map(([key,zh,en])=>
   [t(zh,en),...rows.map(r=>display(key,r[key]))]);
  body.push([t('原表证据','Source IDs'),...rows.map(r=>r.inputs.join(' / '))]);
  const note=t('A 为历史列报，横线为缺失或不可比。收入影响按上年营业利润率计算，利润率影响按当年收入计算，尾差来自舍入。此拆解不能确定量价原因，现金差额不等于企业自由现金流。','A = reported. Dashes indicate missing or incomparable data. Revenue effect uses prior margin, margin effect uses current revenue. Rounding may differ. No price/volume attribution or FCFF implied.');
  return {title,head,body,note};
 }
 function renderAnalystPack(pack){
  if(!pack||typeof pack!=='object')return null;
  const wrap=el('section',null,'bp-analyst-pack');
  const bridge=bridgeTable(pack.annual_bridge);
  if(bridge){
   const box=el('div',null,'bp-ap-table-box bp-ap-bridge');
   box.tabIndex=0;box.setAttribute('role','region');box.setAttribute('aria-label',bridge.title);
   const tbl=el('table',null,'bp-ap-table'),head=el('thead'),body=el('tbody');
   for(const cells of [bridge.head,...bridge.body]){
    const header=cells===bridge.head,tr=el('tr');
    cells.forEach((value,i)=>{
     const cell=el(header||i===0?'th':'td',value);
     if(header||i===0)cell.scope=header?'col':'row';
     tr.append(cell);
    });
    (header?head:body).append(tr);
   }
   tbl.append(head,body);box.append(tbl);
   wrap.append(el('h3',bridge.title,'bp-ap-title'),box,el('small',bridge.note,'sub bp-ap-note'));
  }
  const val=pack.valuation_scenarios;
  if(val&&Array.isArray(val.methods)&&val.methods.length){
   const block=el('div',null,'bp-ap-block');
   block.append(el('h3',t('静态倍数敏感性（非盈利预测或目标价）','Static multiple sensitivity (no forecast or target)'),'bp-ap-title'));
   if(val.current_price_cny)block.append(el('p',t('基准现价：','Base price: ')+val.current_price_cny+' CNY'+(val.pe_used?' · PE '+val.pe_used:'')+(val.pb_used?' · PB '+val.pb_used:'')+(val.total_market_cap_yi?t(' · 总市值 ',' · Mkt Cap ')+val.total_market_cap_yi+t(' 亿元',' ×100M CNY'):''),'sub'));
   const tablesRow=el('div',null,'bp-ap-tables');
   for(const m of val.methods){
    const tblBox=el('div',null,'bp-ap-table-box');
    const tbl=el('table',null,'bp-ap-table');
    const thead=el('thead'),hr=el('tr');
    for(const col of [m.method,t('情景倍数','Multiple'),t('隐含估值 (CNY)','Implied (CNY)'),t('相对现价','vs Spot')])hr.append(el('th',col));
    thead.append(hr);tbl.append(thead);
    const tbody=el('tbody');
    for(const r of m.scenarios||[]){
     const tr=el('tr');
     tr.append(el('td',r.scenario),el('td',r.multiple_assumption+'×'),el('td',r.implied_value_cny),el('td',(Number(r.vs_current_pct)>0?'+':'')+r.vs_current_pct+'%'));
     tbody.append(tr);
    }
    tbl.append(tbody);tblBox.append(tbl);
    if(m.basis_note)tblBox.append(el('small',m.formula+' · '+m.basis_note,'sub bp-ap-note'));
    tablesRow.append(tblBox);
   }
   block.append(tablesRow);
   wrap.append(block);
  }
  const kpis=[];
  const fin=pack.financial_quality;
  if(fin){
   if(fin.ocf_to_net_profit)kpis.push([t('经营现金流 / 归母利润','OCF / parent profit'),fin.ocf_to_net_profit,fin.period_end||'']);
   if(fin.roe_period_pct)kpis.push([t('归母利润 / 期末总权益','Parent profit / closing equity'),fin.roe_period_pct+'%',fin.period_end||'']);
   if(fin.debt_to_assets_pct)kpis.push([t('资产负债率','Debt/Assets'),fin.debt_to_assets_pct+'%','']);
   if(fin.operating_margin_pct)kpis.push([t('营业利润率','Op Margin'),fin.operating_margin_pct+'%','']);
  }
  const tech=pack.technical_risk;
  if(tech){
   if(tech.annualized_volatility_pct)kpis.push([t('年化波动率','Ann. Vol'),tech.annualized_volatility_pct+'%',tech.window_bars?tech.window_bars+'d':'']);
   if(tech.max_drawdown_pct)kpis.push([t('最大回撤','Max DD'),'-'+tech.max_drawdown_pct+'%','']);
   if(tech.volume_ratio_vs_20d)kpis.push([t('20日量比','Vol Ratio'),tech.volume_ratio_vs_20d+'×','']);
  }
  const df=pack.dividend_and_flow;
  if(df?.dividend?.single_plan_pretax_yield_pct)kpis.push([t('参考股息率(税前)','Est. Yield'),df.dividend.single_plan_pretax_yield_pct+'%','']);
  if(df?.money_flow_5d?.main_net_total_wan_cny)kpis.push([t('5日主力净流','5d Main Flow'),df.money_flow_5d.main_net_total_wan_cny+t(' 万',' ×10k'),df.money_flow_5d.direction||'']);
  if(kpis.length){
   const grid=el('div',null,'bp-ap-kpis');
   for(const [k,v,sub] of kpis){
    const card=el('div',null,'bp-ap-kpi');
    card.append(el('small',k),el('strong',v));
    if(sub)card.append(el('span',sub));
    grid.append(card);
   }
   wrap.append(grid);
  }
  if(Array.isArray(pack.falsification_triggers)&&pack.falsification_triggers.length){
   const box=el('details',null,'bp-ap-triggers');
   box.append(el('summary',t('可量化证伪条件与跟踪阈值（','Quantifiable Falsification Triggers (')+pack.falsification_triggers.length+')'));
   const ul=el('ul');
   for(const tg of pack.falsification_triggers)ul.append(el('li','['+tg.dimension+'] '+tg.condition+' — '+tg.meaning));
   box.append(ul);wrap.append(box);
  }
  return wrap.childNodes.length?wrap:null;
 }
 // Keep the saved evidence intact. Only human-readable fields go into reports.
 function evidenceView(e){
  const labels={
   assumptions:t('情景假设（手动输入或示例）','Scenario assumptions (manual or example inputs)'),
   forecast:t('情景测算（不代表公司指引）','Scenario estimates, not company guidance'),
   valuation:t('估值与敏感性（不代表目标价）','Valuation and sensitivity, not a price target'),
   audit:t('财务核对与风险提示（未独立核验）','Financial checks and risks (not independently verified)'),
   reference_price:t('参考报价（非实时）','Reference quote (not live)'),
   peer_inputs:t('可比公司与排除原因','Peer companies and exclusions'),
   quant_annual_bridge:t('年度合并报表与营业利润变动（元，非历史时点快照）','Annual consolidated results and operating profit changes (CNY, not point-in-time data)')
  };
  const sources={
   '本地确定性财务模型':t('本机财务测算','Local financial calculations'),
   '用户录入 · 未独立验证':t('手动录入 · 未独立核验','Manual input · Unverified'),
   '用户提供 · 未独立验证':t('用户提供 · 未独立核验','User-provided · Unverified'),
   '本地显式情景假设':t('本机情景假设','Local scenario assumptions'),
   'BeyondPrice Quant Engine':t('价格之外 · 量化分析','BeyondPrice · Quantitative analysis'),
   '纯合成教学样例':t('虚构教学示例','Fictional example')
  };
  const view={label:Object.hasOwn(labels,e.kind)?labels[e.kind]:e.label,source:Object.hasOwn(sources,e.source)?sources[e.source]:e.source,lines:[],raw:null};
  const raw=String(e.value??'');
  if(!/^\s*[\[{]/.test(raw)){view.lines.push(raw);return view;}
  let data;
  try{data=JSON.parse(raw);}catch{view.lines.push(raw);return view;}
  if(!data||typeof data!=='object'){view.lines.push(raw);return view;}
  const lines=view.lines;
  const cases={bear:t('保守','Bear'),base:t('基准','Base'),bull:t('乐观','Bull')};
  const fields={
   revenue:t('营业收入','Revenue'),net_income:t('净利润','Net income'),op_profit:t('营业利润','Operating profit'),
   ocf:t('经营现金流','Operating cash flow'),capex:t('资本支出','Capital expenditure'),shares:t('股数','Shares'),
   assets:t('资产','Assets'),liabilities:t('负债','Liabilities'),total_equity:t('总权益','Total equity'),
   last_price:t('最新价','Last price'),pe_dynamic:t('动态市盈率','Dynamic P/E'),pb:t('市净率','P/B'),
   price:t('价格','Price'),currency:t('币种','Currency'),date:t('日期','Date'),
   annualized_volatility_pct:t('年化波动率 (%)','Annualized volatility (%)'),max_drawdown_pct:t('最大回撤 (%)','Max drawdown (%)'),
   debt_to_assets_pct:t('资产负债率 (%)','Debt to assets (%)'),operating_margin_pct:t('营业利润率 (%)','Operating margin (%)')
  };
  if(e.kind==='announcement_provider_interpretation'){
   if(typeof data.title==='string')lines.push(data.title);
   if(typeof data.report_period==='string'&&data.report_period)lines.push(t('报告期 ','Period ')+data.report_period);
   if(Array.isArray(data.interpretation))for(const p of data.interpretation.slice(0,3)){
    if(typeof p?.title==='string'&&typeof p.content==='string')lines.push(p.title+' · '+p.content);
   }
  }else if(e.kind==='audit'){
   const checks=Array.isArray(data.checks)?data.checks:[];
   if(checks.length)lines.push(t('通过核对 ','Checks passed ')+checks.filter(c=>c?.status==='pass').length+'/'+checks.length+
    t(' · 需复查 ',' · Review ')+checks.filter(c=>c?.status==='review').length+t(' · 资料不足 ',' · Missing inputs ')+checks.filter(c=>c?.status==='blocked').length);
   const flags=[...(Array.isArray(data.flags)?data.flags:[])];
   if(Array.isArray(data.history))for(const y of data.history)if(Array.isArray(y?.flags))flags.push(...y.flags);
   for(const f of flags){
    if(f?.code==='HISTORY_NOT_INDEPENDENTLY_VERIFIED')lines.push(t('历史和可比数据未经独立核验，请核对原始披露。','Check the original filings. Historical and peer data are unverified.'));
    else if(f?.code==='SYNTHETIC_HISTORY')lines.push(t('历史和可比数据均为虚构示例。','Historical and peer figures are fictional examples.'));
    else if(typeof f?.message==='string')lines.push([f.year,cases[f.scenario],f.message].filter(Boolean).join(' · '));
   }
  }else if(e.kind==='forecast'||e.kind==='valuation'||e.kind==='assumptions'){
   for(const [key,name] of Object.entries(cases)){
    if(e.kind==='assumptions'){
     const count=Object.values(data[key]||{}).filter(v=>v!=null).length;
     lines.push(name+' · '+(count?t('已填假设 ','Inputs provided ')+count:t('未填写假设','No assumptions entered')));
    }else if(e.kind==='forecast'){
     const sample=Array.isArray(data)&&data.find(x=>x?.id===key);
     const year=Array.isArray(sample?.years)&&sample.years.at(-1);
     lines.push(name+' · '+(year?year.year+' '+t('净利润 ','Net income ')+(year.net_income??'—'):t('未生成预测，请核对输入','Forecast unavailable. Check inputs.')));
    }else{
     const result=data.absolute?.[key];
     lines.push(name+' · '+(result?.status==='ready'&&result.per_share!=null?t('每股估值 ','Value per share ')+result.per_share:t('未得出估值，请核对输入','No valuation. Check inputs.')));
    }
   }
  }else{
   if(e.kind==='normalized_history'&&Number.isInteger(data.year)){
    const refs=String(e.label).match(/\bE\d+\b/g)||[];
    view.label=data.year+t(' 年财务数据',' financial data')+(refs.length?' · '+refs.join(', '):'');
   }
   for(const [key,name] of Object.entries(fields)){
    if(['string','number'].includes(typeof data[key]))lines.push(name+' '+data[key]);
   }
  }
  view.raw=raw;
  if(!lines.length)lines.push(t('请在原报告的证据明细中核对完整数据。','See the original report’s evidence details for the full data.'));
  return view;
 }
 function buildMarkdown(row){
  const lines=['# '+t('BeyondPrice 投研报告','BeyondPrice research report')+' · '+reportSubject(row),'','> '+t('报告编号：','Report ID: ')+row.id,'','> '+t('生成时间：','Created: ')+(row.created_at||''),'','> '+t('模型：','Model: ')+(row.model||''),'','> '+t('问题：','Question: ')+row.question,''];
  const qm=row.quality_meta;
  if(row.symbol==='GENERAL'&&!row.evidence.length)lines.push('> '+t('本回答基于模型知识，未核验行情或外部资料。','This answer uses model knowledge, without verified market data or external sources.'),'');
  if(qm){
   if(typeof qm.cited_evidence==='number'&&typeof qm.total_evidence==='number')lines.push(t('**证据引用**：','**Evidence cited**: ')+qm.cited_evidence+'/'+qm.total_evidence+(qm.cross_verified?t(' · 双源核验一致',' · Cross-verified'):''),'');
  }
  for(const note of reportNotes(qm?.report_review))lines.push('> '+note,'');
  if(qm?.studio_review?.status&&qm.studio_review.status!=='reviewable')lines.push('> '+reviewWarning(),'');
  const bridge=bridgeTable(row.analyst_pack?.annual_bridge);
  if(bridge){
   lines.push('## '+bridge.title,'','| '+bridge.head.join(' | ')+' |','| '+bridge.head.map(()=>'---').join(' | ')+' |');
   for(const cells of bridge.body)lines.push('| '+cells.join(' | ')+' |');
   lines.push('',bridge.note,'');
  }
  const val=row.analyst_pack?.valuation_scenarios;
  if(val?.methods?.length){
   lines.push('## '+t('静态倍数敏感性（非盈利预测或目标价）','Static multiple sensitivity (no forecast or price target)'),'');
   for(const m of val.methods){
    lines.push('### '+m.method+' · '+t('基准现价 ','Base price ')+val.current_price_cny+' CNY','');
    lines.push(t('| 情景 | 假设倍数 | 隐含估值 (CNY) | 相对现价 |','| Case | Assumed multiple | Implied value (CNY) | vs. current price |'),'| --- | --- | --- | --- |');
    for(const r of m.scenarios||[])lines.push('| '+r.scenario+' | '+r.multiple_assumption+'× | '+r.implied_value_cny+' | '+(Number(r.vs_current_pct)>0?'+':'')+r.vs_current_pct+'% |');
    lines.push('',m.formula+'；'+m.basis_note,'');
   }
  }
  if(row.incomplete)lines.push('> '+t('回复未完成，保留已收到的内容。','Incomplete reply; received content is preserved.'),'');
  lines.push(row.answer,'');
  if(Array.isArray(row.analyst_pack?.falsification_triggers)&&row.analyst_pack.falsification_triggers.length){
   lines.push('## '+t('证伪跟踪清单','Falsification checklist'),'');
   for(const tg of row.analyst_pack.falsification_triggers)lines.push('- **['+tg.dimension+']** '+tg.condition+' — '+tg.meaning);
   lines.push('');
  }
  if(row.evidence?.length){
   lines.push('## '+t('证据附录','Evidence appendix'),'',t('下表为保存时的资料摘要。完整数据可在原对话的证据明细中查看。','This table summarizes the saved evidence. For full data, open the evidence in the original conversation.'),'',t('| ID | 指标 | 来源 | 时间 | 值 |','| ID | Indicator | Source | Date | Value |'),'| --- | --- | --- | --- | --- |');
   lines.push(...row.evidence.map(e=>{
    const v=evidenceView(e);
    const cells=[e.id,v.label,v.source,e.as_of,v.lines.join(' · ')];
    return '| '+cells.map(x=>String(x??'').replace(/[\r\n|]/g,' ')).join(' | ')+' |';
   }));
   lines.push('');
  }
  lines.push('---','','*'+t('本记录仅供研究参考，不构成投资建议。请结合正文中的证据和数据范围核对信息。','For research only. Not investment advice. Check the evidence and data scope.')+'*');
  return lines.join('\n');
 }
 function downloadMarkdown(row){
  const day=String(row.created_at||new Date().toISOString()).slice(0,10);
  const blob=new Blob([buildMarkdown(row)],{type:'text/markdown;charset=utf-8'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');
  a.href=url;a.download='BeyondPrice-'+reportSubject(row).replace(/[^A-Za-z0-9.\u4e00-\u9fff-]+/g,'-')+'-'+day+'.md';
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),4000);
 }
 function reportSubject(row){
  return row.quality_meta?.studio_subject||(row.symbol==='GENERAL'?t('综合研究','General research'):row.symbol==='EDUCATION'?t('投资知识','Investor education'):row.symbol);
 }
 function conclusionLines(row){
  const lines=row.answer.split(/\r?\n/), heading=/^#{1,6}\s+/;
  const start=lines.findIndex(line=>heading.test(line)&&/结论|核心观点|conclusion|executive summary|core takeaway/i.test(line));
  const end=lines.findIndex((line,i)=>i>start&&heading.test(line));
  return (start>=0?lines.slice(start+1,end<0?undefined:end):lines)
   .map(line=>line.trim()).filter(line=>line&&!heading.test(line)).slice(0,4);
 }
 function renderConclusion(row){
  const box=el('section',null,'bp-report-conclusion');
  const hasHeading=row.answer.split(/\r?\n/).some(line=>/^#{1,6}\s+.*(?:结论|核心观点|conclusion|executive summary|core takeaway)/i.test(line));
  box.append(el('h2',hasHeading&&!row.incomplete?t('研究结论','Research conclusion'):t('正文摘要','Report excerpt')));
  for(const line of conclusionLines(row)){
   const p=el('p');appendInline(p,line);box.append(p);
  }
  return box;
 }
 function cleanReportCopy(node){
  const copy=node.cloneNode(true);
  copy.querySelectorAll('.bp-chat-review-action,.bp-report-attachment,.bp-research-diagnostics,.bp-evidence-raw').forEach(n=>n.remove());
  copy.querySelector('.bp-report-inline-body > summary')?.remove();
  for(const detail of copy.querySelectorAll('details')){
   const title=detail.querySelector(':scope > summary');
   if(title)title.replaceWith(el('h3',title.textContent));
   const area=el('section',null,detail.className);area.append(...detail.childNodes);detail.replaceWith(area);
  }
  for(const link of copy.querySelectorAll('.bp-research-citation'))link.replaceWith(document.createTextNode(link.textContent));
  return copy;
 }
 function renderDocument(row,reportNode){
  const main=el('div',null,'bp-report-document');
  main.append(el('h1',t('深度研究报告','In-depth research report')+' · '+reportSubject(row)));
  main.append(el('p',[row.model,row.created_at&&window.BPDisplay.time(row.created_at)].filter(Boolean).join(' · '),'sub'));
  main.append(cleanReportCopy(reportNode));
  return main;
 }
 function downloadWord(row,reportNode){
  if(!window.BPResearchDocument)return;
  const doc=renderDocument(row,reportNode),blocks=[];
  function collect(node){
   const tag=node.tagName;
   const value=node.textContent.trim();
   if(!value)return;
   if(tag==='TABLE'){
    blocks.push({type:'table',rows:Array.from(node.rows,row=>Array.from(row.cells,cell=>cell.textContent.trim()))});return;
   }
   if(['H1','H2','H3','H4','H5','P','LI','SMALL','B'].includes(tag)&&!node.querySelector('li,table')&&!(tag==='LI'&&node.querySelector('p,b,small'))){
    const type=tag==='H1'?'Title':tag==='H2'?'Heading1':tag.startsWith('H')?'Heading2':'Normal';
    blocks.push({type,text:tag==='P'&&node.querySelector('a')?[value,...Array.from(node.querySelectorAll('a'),a=>a.href)].join('\n'):value});
    return;
   }
   for(const child of node.children)collect(child);
  }
  collect(doc);
  const url=URL.createObjectURL(window.BPResearchDocument.make(blocks)),a=el('a');
  a.href=url;
  a.download='BeyondPrice-'+reportSubject(row).replace(/[^A-Za-z0-9._-]/g,'_')+'-'+row.id+'.docx';
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),4000);
 }
 function renderSavedModel(evidence){
  const wrap=el('div',null,'bp-analyst-pack');
  const byKind=Object.fromEntries(evidence.map(row=>[row.kind,row]));
  const parse=key=>{try{return JSON.parse(byKind[key]?.value);}catch{return null;}};
  const format=value=>{
   if(value==null||value==='')return '—';
   const number=Number(value);
   return Number.isFinite(number)?new Intl.NumberFormat(document.documentElement.lang,{maximumFractionDigits:2}).format(number):'—';
  };
  function factTable(heading,columns,rows){
   if(!rows.length)return;
   const box=el('div',null,'bp-ap-table-box');
   box.append(el('h3',heading,'bp-ap-title'));
   const table=el('table',null,'bp-ap-table'),head=el('thead'),hr=el('tr'),body=el('tbody');
   for(const label of columns){const cell=el('th',label);cell.scope='col';hr.append(cell);}
   head.append(hr);
   for(const row of rows){
    const tr=el('tr');
    for(const value of row)tr.append(el('td',value));
    body.append(tr);
   }
   table.append(head,body);box.append(table);wrap.append(box);
  }
  const forecast=parse('forecast');
  if(Array.isArray(forecast)){
   const cases={bear:t('保守','Bear'),base:t('基准','Base'),bull:t('乐观','Bull')};
   factTable(t('盈利与现金流情景','Earnings and cash-flow scenarios')+' ['+byKind.forecast.id+']',
    [t('情景','Case'),t('财年','Year'),t('收入','Revenue'),t('净利润','Net income'),'EPS','FCFF'],
    forecast.flatMap(x=>Array.isArray(x.years)?x.years.map(y=>[cases[x.id]??x.id,y.year,...[y.revenue,y.net_income,y.eps,y.fcff].map(format)]):[]));
   for(const item of forecast){
    if(item.years?.length)continue;
    wrap.append(el('p',(cases[item.id]??item.id)+' '+t('缺少预测输入','Missing forecast inputs')+' ['+byKind.forecast.id+']','sub'));
   }
  }
  const valuation=parse('valuation');
  if(valuation?.absolute){
   const values=Object.entries(valuation.absolute).map(([name,item])=>[name,format(item.per_share),
    format(item.enterprise_value),format(item.equity_value),item.status==='ready'?t('已测算','Calculated'):t('见估值证据与缺项','See valuation evidence')]);
   factTable(t('估值结果','Valuation')+' ['+byKind.valuation.id+']',[t('情景','Case'),t('每股','Per share'),'EV',t('权益价值','Equity'),t('状态','Status')],values);
  }
  return wrap.childNodes.length?wrap:null;
 }
 function studyControl(s){
  const open=button(t('研报资料','Report sources'),'bp-chat-utility');
  const modal=el('dialog',null,'bp-study-sources');
  modal.setAttribute('aria-label',t('本机深度研报资料','Local report sources'));
  const summary=el('p',null,'sub');summary.setAttribute('role','status');
  const select=el('select');select.setAttribute('aria-label',t('已保存的研报资料','Saved report sources'));
  const apply=button(t('引用选中资料','Use selected sources'),'bp-chat-review-button');
  const clear=button(t('取消引用','Clear selection'),'bp-chat-review-button');
  const close=button(t('关闭','Close'),'bp-chat-review-button');
  const box=el('div',null,'bp-study-actions');box.append(apply,clear,close);
  const company=el('details');company.append(el('summary',t('读取另一家公司','Read another company')));
  const symbol=el('input');
  symbol.type='text';symbol.maxLength=16;symbol.placeholder='300750.SZ / NVDA';
  symbol.setAttribute('aria-label',t('公司证券代码','Company ticker'));
  const industry=el('select');industry.setAttribute('aria-label',t('行业模型','Sector model'));
  for(const [id,name,en] of [
   ['manufacturing','制造','Manufacturing'],['consumer','消费','Consumer'],['bank','银行','Bank'],
   ['semiconductor','半导体','Semiconductor'],['software','订阅软件','Software'],['resources','资源','Resources']
  ])industry.append(new Option(t(name,en),id));
  const fetchCompany=button(t('读取公司公开资料','Read public company data'),'bp-chat-review-button');
  const group=el('div',null,'bp-study-actions');group.append(symbol,industry,fetchCompany);company.append(group);
  const review=button(t('在右栏查看已引用资料','View selected sources in preview'),'bp-chat-review-button');
  review.hidden=true;
  modal.append(el('h2',t('研报资料','Report sources')),summary,select,box,company,review);

  const choose=pack=>{
   if(!persistedId.test(pack?.draft_id??'')||typeof pack.draft?.symbol!=='string'||!Array.isArray(pack.evidence)||typeof pack.report!=='string')throw fail('INVALID_RESPONSE');
   s.study=pack;
   s.modePicker.value='report';
   review.hidden=false;
   open.textContent=t('研报资料','Report sources')+' · '+pack.draft.symbol;
   s.status.textContent=t('已选中资料。发送时会确认是否将资料交给当前模型。','Sources selected. Confirm before sending them to the model.');
   controls(s);
  };
  function handle(action,done){
   for(const node of [apply,fetchCompany,select])node.disabled=true;
   summary.textContent=t('正在读取本机资料…','Reading local sources…');
   return request(studyEndpoint,action).then(pack=>{
    if(modal.open)done(pack);
   }).catch(()=>{
    summary.textContent=t('无法读取研报资料，请检查数据源或选择已保存的资料。','Report sources are unavailable. Check the source or choose saved sources.');
   }).finally(()=>{
    for(const node of [apply,fetchCompany,select])node.disabled=false;
    apply.disabled=!persistedId.test(select.value);
   });
  }
  close.addEventListener('click',()=>modal.close());
  clear.addEventListener('click',()=>{
   s.study=null;review.hidden=true;open.textContent=t('研报资料','Report sources');modal.close();controls(s);
  });
  select.addEventListener('change',()=>{apply.disabled=!persistedId.test(select.value);});
  open.addEventListener('click',()=>{
   if(s.busy)return;
   modal.showModal();
   select.replaceChildren(new Option(t('选择已保存的资料','Choose saved sources'),''));
   void handle({action:'history'},data=>{
    for(const row of (Array.isArray(data?.items)?data.items:[])){
     if(persistedId.test(row?.draft_id??''))select.append(new Option([row.symbol,row.origin,row.created_at?.slice(0,10)].filter(Boolean).join(' · '),row.draft_id));
    }
    if(s.study&&Array.from(select.options).some(o=>o.value===s.study.draft_id))select.value=s.study.draft_id;
    summary.textContent=t('选择快照后，资料仅随本轮深度研报使用。','Choose a saved snapshot for the deep report.');
   });
  });
  apply.addEventListener('click',()=>{
   if(persistedId.test(select.value))void handle({action:'get',draft_id:select.value},pack=>{choose(pack);modal.close();});
  });
  fetchCompany.addEventListener('click',()=>{
   const code=symbol.value.trim().toUpperCase();
   if(!/^(?:[0-9]{6}\.(?:SH|SZ)|[A-Z][A-Z0-9.-]{0,12})$/.test(code)){
    summary.textContent=t('请填写公司证券代码。','Enter a stock ticker.');return;
   }
   void handle({action:'company',symbol:code,industry:industry.value},pack=>{choose(pack);modal.close();});
  });
  s.previewStudy=()=>{
   const pack=s.study;if(!pack)return;
   const row={id:pack.draft_id,symbol:pack.draft.symbol,question:t('查看已保存的研究资料','View saved research sources'),
    answer:pack.report,created_at:pack.created_at,model:t('本地财务模型','Local financial model'),evidence:pack.evidence,
    report_mode:'report',quality_meta:{studio_id:pack.draft_id,studio_subject:pack.draft.symbol}};
   const turn=report(s,row),node=turn.querySelector('.bp-research-report');
   modal.close();s.openReportPreview(row,node,open);
  };
  review.addEventListener('click',s.previewStudy);
  s.loadStudy=async id=>{
   try{const pack=await request(studyEndpoint,{action:'get',draft_id:id});if(current===s){choose(pack);s.previewStudy();}}
   catch{s.status.textContent=t('该研报资料尚未保存在本机。','This research snapshot is unavailable on this workstation.');}
  };
  s.studyButton=open;
  return {open,modal};
 }
 function previewTools(s){
  const panel=el('aside',null,'bp-chat-report-preview');
  panel.hidden=true;panel.setAttribute('aria-label',t('研报右栏预览','Report preview'));
  const toolbar=el('div',null,'bp-report-preview-toolbar');
  const close=button(t('收起','Close'),'bp-chat-review-button');
  const size=el('details',null,'bp-report-preview-size');
  size.append(el('summary',t('尺寸','Size')));
  const content=el('div',null,'bp-report-preview-content');content.tabIndex=0;
  toolbar.append(el('strong',t('研报预览','Report preview')),size,close);
  panel.append(toolbar,content);
  const key='beyondprice.research.preview-size.v1';
  let saved={};try{saved=JSON.parse(localStorage.getItem(key))||{};}catch{}
  const settings={};
  for(const [id,label,min,max,value,unit] of [
   ['width',t('右栏宽度','Preview width'),280,620,420,'px'],
   ['height',t('预览高度','Preview height'),35,95,88,'vh'],
   ['composer',t('输入区高度','Composer height'),54,210,88,'px']
  ]){
   const l=el('label',label),range=el('input');range.type='range';range.min=min;range.max=max;range.value=Number.isSafeInteger(saved[id])?saved[id]:value;
   l.append(range);size.append(l);settings[id]=range;
   function apply(){s.section.style.setProperty('--bp-preview-'+id,range.value+unit);}
   apply();range.addEventListener('input',()=>{
    apply();
    try{localStorage.setItem(key,JSON.stringify(Object.fromEntries(Object.entries(settings).map(([k,v])=>[k,v.valueAsNumber]))));}catch{}
    latestState(s);
   });
  }
  function hide(){
   panel.hidden=true;s.section.classList.remove('bp-chat-report-open');content.replaceChildren();
   s.previewTrigger?.setAttribute('aria-expanded','false');
   if(s.previewTrigger?.isConnected)s.previewTrigger.focus({preventScroll:true});
   s.previewTrigger=null;queueTurnRail(s);
  }
  close.addEventListener('click',hide);
  panel.addEventListener('keydown',e=>{if(e.key==='Escape')hide();});
  s.openReportPreview=(row,node,trigger)=>{
   s.previewTrigger?.setAttribute('aria-expanded','false');s.previewTrigger=trigger;
   trigger?.setAttribute('aria-expanded','true');
   content.replaceChildren(renderDocument(row,node));panel.hidden=false;
   s.section.classList.add('bp-chat-report-open');content.scrollTop=0;content.focus({preventScroll:true});queueTurnRail(s);
  };
  return panel;
 }
 function printReport(row,reportNode){
  const win=window.open('','_blank','width=900,height=720');
  if(!win)return;
  win.opener=null;
  const doc=win.document;
  doc.title='BeyondPrice '+reportSubject(row);
  doc.documentElement.lang=document.documentElement.lang;
  const css=doc.createElement('link');
  css.rel='stylesheet';css.href=new URL('/workbench/ai-tools.css',location.origin).href;
  const body=doc.body;
  body.append(el('h1',t('BeyondPrice 投研报告','BeyondPrice research report')+' · '+reportSubject(row)));
  body.append(el('p',t('报告编号：','Report ID: ')+row.id+' · '+t('生成时间：','Created: ')+(row.created_at||'')+' · '+t('模型：','Model: ')+(row.model||''),'meta'));
  body.append(cleanReportCopy(reportNode));
  win.focus();
  let printed=false;
  const print=()=>{if(printed||win.closed)return;printed=true;win.print();};
  css.onload=css.onerror=print;
  doc.head.append(css);
  setTimeout(print,1500);
 }
 function report(s,row){
  const turn=el('article',null,'bp-research-turn');turn.dataset.researchId=row.id;turn.tabIndex=-1;
  const question=el('div',null,'bp-chat-user');
  question.append(el('p',row.question));turn.append(question);
  const isDeep=row.report_mode==='report'||row.quality_meta?.mode==='institutional_report';
  const d=el('div',null,'bp-research-report'+(isDeep?' bp-research-report-deep':''));
  const when=typeof row.created_at==='string'?window.BPDisplay.time(row.created_at):'';
  const scope=row.symbol==='GENERAL'?(row.evidence.length?t('开放研究 · 公共数据','Open research · public data'):t('开放研究 · 模型知识，非已核验行情','Open research · model knowledge, not verified market data')):
   row.symbol==='EDUCATION'?t('投资知识 · 不针对标的','Investor education · no instrument'):Array.isArray(row.symbols)?row.symbols.filter(v=>ticker.test(v)).join(' / ')||row.symbol:row.symbol;
  const qm=row.quality_meta;
  const metaParts=[isDeep?t('深度研报','Deep report'):t('AI 研究','AI research'),qm?.studio_subject||scope,when];
  if(qm?.coverage_score)metaParts.push(t('覆盖 ','Coverage ')+qm.coverage_score);
  if(typeof qm?.cited_evidence==='number'&&typeof qm?.total_evidence==='number')metaParts.push(t('引用 ','Cited ')+qm.cited_evidence+'/'+qm.total_evidence);
  if(qm?.cross_verified===true)metaParts.push(t('双源核验一致','Cross-verified'));
  d.append(el('p',metaParts.filter(v=>typeof v==='string'&&v).join(' · '),'bp-chat-response-meta'));
  let reportBody=d;
  if(isDeep){
   d.append(renderConclusion(row));
   const card=el('div',null,'bp-report-attachment');
   const name=el('strong',t('深度研究报告','In-depth research report'));
   const preview=button(t('预览报告','Preview'),'bp-chat-review-button');preview.setAttribute('aria-expanded','false');
   preview.addEventListener('click',()=>s.openReportPreview(row,d,preview));
   const docx=button(t('下载 Word','Download Word'),'bp-chat-review-button');docx.hidden=!window.BPResearchDocument;
   docx.addEventListener('click',()=>downloadWord(row,d));
   const pdf=button(t('打印 / PDF','Print / PDF'),'bp-chat-review-button');pdf.addEventListener('click',()=>printReport(row,d));
   card.append(name,preview,docx,pdf);d.append(card);
   reportBody=el('details',null,'bp-report-inline-body');
   reportBody.append(el('summary',t('在对话中展开报告正文与证据','Expand report and evidence in the conversation')));
  }
  // Keep completion and evidence warnings visible even when the report is collapsed.
  if(row.incomplete===true)d.append(el('p',t('回复未完成：服务商因长度限制停止，以下保留已收到的正文。','Incomplete reply: the provider stopped at a length limit. Received text is preserved.'),'bp-research-incomplete'));

  if(row.notification_state==="queue_unavailable")d.append(el("p",t("研究已保存，但未能安排发送提醒。","Research saved. The notification could not be scheduled."),"bp-research-incomplete"));
  const notes=reportNotes(qm?.report_review);
  if(notes.length)d.append(el('p',notes.join(' '),'bp-report-notes'));
  if(qm?.studio_review?.status&&qm.studio_review.status!=='reviewable'){
   d.append(el('p',reviewWarning(),'bp-report-notes'));
  }
  if(isDeep)d.append(reportBody);
  const packNode=qm?.studio_subject?renderSavedModel(row.evidence):renderAnalystPack(row.analyst_pack);
  if(packNode)reportBody.append(packNode);
  const answer=el('div',null,'bp-research-answer');
  const factsById=new Map();
  for(const fact of row.evidence.slice(0,isDeep?100:20)){
   if(fact&&/^E[0-9]{1,3}$/.test(fact.id)&&typeof fact.label==='string'&&!factsById.has(fact.id))factsById.set(fact.id,fact);
  }
  const cited=new Set(),targets=new Map();
  let evidenceDetails;
  for(const raw of row.answer.split(/\r?\n/)){
   const heading=isDeep&&raw.match(/^(#{1,3})\s+/);
   const line=heading?raw.slice(heading[0].length):raw;
   if(!line.trim())continue;
   const paragraph=heading?el('h'+(heading[1].length+1),null,'bp-report-h'+(heading[1].length+1)):el('p');
   let offset=0;
   for(const citation of line.matchAll(/\[(E[0-9]{1,3})\]/g)){
    const id=citation[1];
    if(!factsById.has(id))continue;
    appendInline(paragraph,line.slice(offset,citation.index));
    const link=button(citation[0],'bp-research-citation');
    link.setAttribute('aria-label',t('查看本次保存的证据 ','View saved evidence ')+id);
    link.addEventListener('click',()=>{
     const target=targets.get(id);
     if(!target||!evidenceDetails)return;
     evidenceDetails.open=true;
     target.focus({preventScroll:true});
     target.scrollIntoView({block:'nearest'});
    });
    paragraph.append(link);
    cited.add(id);
    offset=citation.index+citation[0].length;
   }
   appendInline(paragraph,line.slice(offset));
   answer.append(paragraph);
  }
  reportBody.append(answer);
  if(factsById.size){
   const ev=evidenceDetails=el('details',null,'bp-research-evidence');
   ev.append(el('summary',t('本次证据快照','Evidence saved with this answer')+' · '+cited.size+'/'+factsById.size+' '+t('条在正文引用','cited')));
   ev.append(el('p',t('以下是当时保存的资料，不是当前行情。引用编号只指向资料，不代表结论已经核实。','These are the original saved observations, not current data. A citation points to a source; it does not verify the claim.'),'sub'));
   const referenced=el('ul'), background=el('ul');
   for(const [id,e] of factsById){
    const item=el('li');
    item.tabIndex=-1;
    targets.set(id,item);
    const view=evidenceView(e);
    item.append(el('b','['+id+'] '+view.label));
    for(const line of view.lines)item.append(el('p',line));
    if(view.raw){
     const full=el('details',null,'bp-evidence-raw');
     full.append(el('summary',t('核对原始数据','Inspect original data')),el('p',view.raw));
     item.append(full);
    }
    const facts=[ticker.test(e.symbol??'')?e.symbol:'',view.source,e.as_of].filter(v=>typeof v==='string'&&v);
    if(facts.length)item.append(el('small',facts.join(' · '),'sub'));
    const links=evidenceLinks(e);
    if(links.length){
     const linkRow=el('p');
     for(const [label,url] of links){
      if(linkRow.childNodes.length)linkRow.append(document.createTextNode(' · '));
      const link=el('a',label);link.href=url;link.target='_blank';link.rel='noopener noreferrer';linkRow.append(link);
     }
     item.append(linkRow);
     if(e.kind==='official_macro_observation')item.append(el('small',t('来源页会随发布更新；本次使用的值和日期以上方快照为准。','The source page updates over time. The observation and date above are the saved snapshot.'),'sub'));
    }else item.append(el('p',t('暂无可核验的外部正文链接','No verified external source link available'),'sub'));
    (cited.has(id)?referenced:background).append(item);
   }
   if(cited.size)ev.append(referenced);
   if(background.childElementCount){
    const more=el('details');
    more.append(el('summary',t('已查到但正文未引用','Retrieved but not cited')+' · '+background.childElementCount),background);
    ev.append(more);
   }
   reportBody.append(ev);
  }
  const trace=Array.isArray(row.tool_trace)?row.tool_trace.filter(v=>typeof v==='string').slice(0,40).map(traceLabel).filter(Boolean):[];
  if(trace.length){
   const steps=el('details',null,'bp-research-evidence');
   steps.append(el('summary',t('公开数据查询','Public data lookups')));
   const list=el('ul');
   for(const item of trace)list.append(el('li',item));
   steps.append(list);
   const b=row.quality_meta?.agent_budget;
   if(b?.engine==='qianzhi-harness'){

    if(b.currency_budget)steps.append(el('p',t('按配置费率预留金额（非账单）：','Reserved under configured tariff (not bill): ')+'¥'+b.currency_budget.reserved_cny+' / ¥'+b.currency_budget.max_cny));
    if(Array.isArray(b.missing_tools)&&b.missing_tools.length)steps.append(el('p',t('未取得的资料：','Unavailable sources: ')+b.missing_tools.map(name=>traceLabel(name+':'+reportSubject(row)+':no_evidence')||t('其他来源','Other sources')).join(' / ')));
    if(Array.isArray(b.conflicting_fields)&&b.conflicting_fields.length)steps.append(el('p',t('部分资料存在不一致，请结合原始来源核对。','Some source values conflict. Check the original materials.')));
   }
   reportBody.append(steps);
  }
  d.append(el('p',t('仅供研究参考，不构成投资建议。','For research only. Not investment advice.'),'sub bp-report-risk'));
  if(row.model||row.generation_limits?.requested_output_tokens){
   const detail=el('details',null,'bp-research-evidence bp-research-diagnostics');
   detail.append(el('summary',t('模型与用量','Model & usage')));
   if(row.model)detail.append(el('p',t('模型：','Model: ')+row.model));
   if(row.generation_limits?.requested_output_tokens)detail.append(el('p',budgetText(row.generation_limits),'sub'));
   d.append(detail);
  }
  if(persistedId.test(row.id)){
   const actions=el('div',null,'bp-chat-review-action');
   const review=button(null,'bp-chat-review-button');review.dataset.reviewToggle='';
   updateReviewButton(review,s,row);
   const exportMd=button(t('导出 Markdown','Export MD'),'bp-chat-review-button');
   exportMd.addEventListener('click',()=>downloadMarkdown(row));
   const exportPdf=button(t('打印 / 存 PDF','Print / PDF'),'bp-chat-review-button');
   exportPdf.addEventListener('click',()=>printReport(row,d));
   const status=el('small',null,'sub');status.dataset.reviewStatus='';status.setAttribute('role','status');
   review.addEventListener('click',()=>void changeReview(s,row));
   actions.append(review,exportMd);if(!isDeep)actions.append(exportPdf);actions.append(status);d.append(actions);
  }
  turn.append(d);return turn;
 }
 function transcriptScroller(s){
  return getComputedStyle(s.history).overflowY==='auto'?s.history:s.section.closest('#body')??s.history;
 }
 function syncTurnRail(s){
  const entries=s.railEntries;
  if(!entries?.length||s.turnRail.node.hidden||!s.section.isConnected)return;
  const box=transcriptScroller(s);
  if(s.railJump&&Math.abs(box.scrollTop-s.railJump.top)<1){
   s.turnRail.setActive(s.railJump.key);return;
  }
  s.railJump=null;
  const bounds=box.getBoundingClientRect();
  const edge=bounds.top+Math.min(96,bounds.height/5);
  const currentEntry=entries.find(entry=>entry.node.getBoundingClientRect().bottom>edge)??entries.at(-1);
  s.turnRail.setActive(currentEntry.key);
 }
 function queueTurnRail(s){
  if(!s||s.railFrame)return;
  s.railFrame=requestAnimationFrame(()=>{s.railFrame=0;syncTurnRail(s);});
 }
 function rebuildTurnRail(s){
  const activeIds=new Set([...s.openReports.map(row=>row.id),s.latest?.id,s.freeReport?.id].filter(Boolean));
  s.railEntries=[...s.history.querySelectorAll('.bp-research-turn')].flatMap(node=>{
   const key=node.dataset.railKey??node.dataset.researchId;
   if(!key||(!node.dataset.railKey&&!activeIds.has(key)))return [];
   const question=node.querySelector('.bp-chat-user')?.textContent?.trim();
   if(!question)return [];
   const preview=node.querySelector('.bp-research-answer p,.bp-chat-stream')?.textContent?.trim().slice(0,180);
   return [{key,question,preview,node}];
  });
  s.turnRail.replace(s.railEntries);
  queueTurnRail(s);
 }
 const nearLatest=box=>box.scrollHeight-box.clientHeight-box.scrollTop<=44;
 function latestState(s){
  if(s.latestAction)s.latestAction.hidden=s.section.classList.contains('bp-chat-welcome')||
   transcriptScroller(s)!==s.history||nearLatest(s.history);
  queueTurnRail(s);
 }
 function drawPending(s){
  if(!s.pendingPreview?.isConnected)return;
  const box=transcriptScroller(s),follow=nearLatest(box);
  s.pendingPreview.textContent=s.previewText??'';
  s.pendingPreview.hidden=!s.previewText;
  if(s.busy&&s.previewStage==='generating')s.status.textContent='';
  s.pendingStage.textContent=s.previewStage==='disconnected'?t('回复暂未确认 · 已显示收到的内容','Reply not confirmed · showing received text'):
   s.previewStage==='generating'?t('正在生成回复…','Writing the reply…'):
    t('正在查找公开资料…','Checking public sources…');
  if(follow)box.scrollTop=box.scrollHeight;
  latestState(s);
 }
 function queuePending(s){
  if(s.previewFrame)return;
  s.previewFrame=requestAnimationFrame(()=>{s.previewFrame=0;drawPending(s);});
 }
 function setFreeReport(s,row){
  if(s.freeReport&&s.freeReport.id!==row.id)s.openReports.unshift(s.freeReport);
  s.openReports=s.openReports.filter(item=>item.id!==row.id);
  if(s.openReports.length>15)s.hasEarlier=true;
  s.openReports=s.openReports.slice(0,15);
  s.freeReport=row;
  if(persistedId.test(row.id))s.tailId=row.id;
 }
 function history(s){
  const box=transcriptScroller(s),top=box.scrollTop,follow=s.jumpLatest||nearLatest(box);
  const scrollEdge=box.getBoundingClientRect().top;
  const anchor=follow?null:[...s.history.querySelectorAll('[data-research-id]')].find(row=>row.getBoundingClientRect().bottom>scrollEdge);
  const anchorTop=anchor?.getBoundingClientRect().top;
  s.jumpLatest=false;
  const active=document.activeElement;
  const selected=s.history.contains(active)?active.closest('[data-research-id]'):null;
  const focusable='a,button,summary,[tabindex]';
  const focusIndex=selected===active?-1:selected?[...selected.querySelectorAll(focusable)].indexOf(active):-1;
  const openDetails=new Map([...s.history.querySelectorAll('[data-research-id]')].map(row=>[
   row.dataset.researchId,[...row.querySelectorAll('details')].map(detail=>detail.open),
  ]));
  s.history.replaceChildren();
  s.historyRange.hidden=!s.hasEarlier;
  const earlier=[...new Map([...s.openReports,...s.items].map(row=>[row.id,row])).values()]
   .filter(row=>row.id!==s.latest?.id&&row.id!==s.freeReport?.id);
  if(s.selectedReport&&s.selectedReport.id!==s.latest?.id&&s.selectedReport.id!==s.freeReport?.id&&!earlier.some(row=>row.id===s.selectedReport.id))earlier.push(s.selectedReport);
  const records=earlier.slice(0,15);
  const target=(historySelection?.symbol===s.symbol?earlier.find(row=>row.id===historySelection.id):null)||s.selectedReport;
  if(target&&target.id!==s.latest?.id&&target.id!==s.freeReport?.id&&!records.some(row=>row.id===target.id))records.push(target);
  records.reverse();
  const emptyState=!records.length&&!s.latest&&!s.freeReport&&!s.pendingQuestion&&!s.failedTurn;
  s.section.classList.toggle('bp-chat-welcome',emptyState);
  if(emptyState){
   const empty=el('div',null,'bp-chat-empty');
   empty.append(el('small',t('投研工作台','Research desk'),'bp-chat-kicker'),el('h1',t('今天想研究什么？','What would you like to research?')),el('p',t('从一个问题出发，用公开资料辅助你的判断。','Start with a question and explore the available evidence.')));
   s.history.append(empty);
  }
  if(s.errorHistory)s.history.append(el('p',t('暂时无法读取本机历史。','Local history is temporarily unavailable.'),'sub'));
  if(records.length){
   const archived=el('div',null,'bp-research-sessions');
   if(!s.tailId)archived.append(el('p',t('此前的研究 · 独立报告','Earlier research · standalone reports'),'bp-chat-response-meta'));
   for(const row of records)archived.append(report(s,row));
   s.history.append(archived);
  }
  if(s.latest)s.history.append(report(s,s.latest));
  if(s.freeReport)s.history.append(report(s,s.freeReport));
  if(s.pendingQuestion){
   const pending=el('article',null,'bp-research-turn');pending.dataset.railKey='pending';pending.tabIndex=-1;
   const preview=el('div',null,'bp-research-report');
   s.pendingStage=el('p',null,'sub bp-chat-stage');s.pendingStage.setAttribute('role','status');
   s.pendingPreview=el('div',null,'bp-chat-stream');s.pendingPreview.hidden=true;
   preview.append(s.pendingStage,s.pendingPreview);
   pending.append(el('p',s.pendingQuestion,'bp-chat-user'),preview);
   s.history.append(pending);drawPending(s);
  }
  if(s.failedTurn){
   const failure=el('article',null,'bp-research-turn');failure.dataset.railKey='failed';failure.tabIndex=-1;
   const failedMessage=el('div',null,'bp-research-report bp-research-failure');
   failedMessage.append(el('strong',t('本次研究未完成','Research not completed')),el('p',s.failedTurn.message,'sub'));
   failure.append(el('p',s.failedTurn.question,'bp-chat-user'),failedMessage);
   s.history.append(failure);
  }
  for(const row of s.history.querySelectorAll('[data-research-id]')){
   const state=openDetails.get(row.dataset.researchId);
   if(state)[...row.querySelectorAll('details')].forEach((detail,i)=>{if(state[i]!==undefined)detail.open=state[i];});
   if(current===s&&selected?.dataset.researchId===row.dataset.researchId){
    const target=row.querySelectorAll(focusable)[focusIndex]??row;
    target.focus({preventScroll:true});
   }
  }
  rebuildTurnRail(s);
  if(s.section.isConnected){
   const currentBox=transcriptScroller(s);
   currentBox.scrollTop=follow?currentBox.scrollHeight:top;
   if(anchor&&currentBox===box){
    const replacement=[...s.history.querySelectorAll('[data-research-id]')].find(row=>row.dataset.researchId===anchor.dataset.researchId);
    if(replacement)currentBox.scrollTop+=replacement.getBoundingClientRect().top-anchorTop;
   }
   latestState(s);
  }
  revealHistory(s);
 }
 function revealHistory(s){
  if(current!==s||!s.section.isConnected||historySelection?.symbol!==s.symbol)return;
  const item=[...s.history.querySelectorAll('[data-research-id]')].find(n=>n.dataset.researchId===historySelection.id);
  if(!item)return;
  historySelection=null;
  requestAnimationFrame(()=>{if(!item.isConnected||current!==s)return;item.focus({preventScroll:true});item.scrollIntoView({block:'nearest'});});
 }
 function openHistory(s,trigger,savedOnly){
  if(!s||s.busy||s.historyOpening)return;
  historyDrawer??=window.MakeResearchHistory?.({onSelect:row=>void resumeConversation(row)});
  if(historyDrawer){s.section.append(historyDrawer.node);historyDrawer.open(trigger,savedOnly);}
 }
 async function readConversation(id){
  const data=await request(endpoint+'/conversation?tail_id='+encodeURIComponent(id));
  if(!Array.isArray(data?.items)||!data.items.length||data.items.at(-1)?.id!==id||
     data.items.some(row=>!(ticker.test(row?.symbol??'')||unscopedSymbol(row?.symbol))||!normalized(row,row.symbol)))throw fail('INVALID_RESPONSE');
  return data;
 }
 async function resumeConversation(row){
  const source=current,host=source?.section.parentElement;
  if(!host||source.busy||source.historyOpening||!persistedId.test(row?.id??''))return;
  source.historyOpening=true;controls(source);
  try{
   const data=await readConversation(row.id);
   if(current!==source||source.section.parentElement!==host)return;
   if((source.question.value.trim()||source.tools?.hasDraft?.())&&
      !window.confirm(t('打开另一段历史会清除当前未发送的草稿。继续？','Opening a conversation clears the current unsent draft. Continue?'))){
    document.querySelector('#brandbar [data-research-header="history"]')?.focus();return;
   }
   source.voice?.stop();historySelection=null;
   blank=create('');blank.initialProfile=source.picker.value;
   blank.openReports=data.items.slice(0,-1).reverse();
   blank.hasEarlier=data.has_earlier===true;
   blank.jumpLatest=true;
   setFreeReport(blank,data.items.at(-1));
   states.set('',blank);host.replaceChildren(blank.section);current=blank;
   history(blank);void profiles(blank);
   blank.question.focus({preventScroll:true});
  }catch{
   if(current===source){
    source.status.textContent=t('未能打开这段对话，请重新从历史打开。','Conversation could not be opened. Try again from history.');
    document.querySelector('#brandbar [data-research-header="history"]')?.focus();
   }
  }finally{source.historyOpening=false;controls(source);}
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
 const tokenText=n=>Number.isSafeInteger(n)&&n>0?new Intl.NumberFormat(document.documentElement.lang).format(n):t('未知','Unknown');
 function budgetText(limits){
  return t('正文请求输出上限：','Requested final answer output cap: ')+tokenText(limits.requested_output_tokens)+t(' 词元；服务商报告输出：',' tokens; provider-reported output: ')+(Number.isSafeInteger(limits.provider_output_tokens)?limits.provider_output_tokens.toLocaleString():t('未知','Unknown'))+
   t('；上下文范围：','; context scope: ')+tokenText(limits.context_window)+t('；停止原因：','; finish reason: ')+(limits.finish_reason==='length'?t('长度限制','Length limit'):limits.finish_reason==='stop'?t('正常停止','Stop'):t('服务商未报告','Not reported by provider'));
 }
 function controls(s){
  const available=!!s.picker.value, loading=s.profileState==='loading', failed=s.profileState==='failed';
  s.picker.disabled=s.busy||!available;
  s.modePicker.disabled=s.busy;
  if(s.studyButton){s.studyButton.disabled=s.busy;s.studyButton.hidden=s.modePicker.value!=='report';}
  s.modelMenu.sync();s.modeMenu.sync();
  s.modeNotice.textContent=s.modePicker.value==='report'&&!s.study&&!s.harnessDeep?t('深度研报暂不可用，可切换标准研报或选择已有资料。','Deep reports are unavailable. Choose a standard report or saved sources.'):'';
  s.modelChoice.hidden=!available;
  s.setup.hidden=available||loading||failed;
  s.reload.hidden=!failed;
  s.send.disabled=s.busy||s.historyOpening||!!pendingId||loading||!available||!s.question.value.trim()||(!s.harnessDeep&&s.modePicker.value==='report'&&!s.study);
  s.send.textContent=s.busy?t('研究中…','Researching…'):t('发送','Send');
  s.reload.disabled=s.busy;
  s.voice?.setBusy(s.busy);
  s.turnActions.hidden=!pendingId||s.busy;
  s.turnActions.querySelectorAll('button').forEach(b=>b.disabled=!!s.recovering);
 }
 function showTurn(s,row){
  if(!(ticker.test(row?.symbol??'')||unscopedSymbol(row?.symbol))||!normalized(row,row.symbol))throw fail('INVALID_RESPONSE');
  s.failedTurn=null;setFreeReport(s,row);s.pendingQuestion='';s.previewText='';
  s.status.textContent=row.incomplete===true?t('已保存收到的部分，没有自动继续生成。','Partial reply saved. No continuation was sent.'):t('已找到这次研究的结果。','This research result was recovered.');
  history(s);
 }
 function clearTurn(id){
  if(pendingId!==id||readPending()!==id)return;
  rememberTurn(null);if(current)controls(current);
 }
 async function recoverTurn(s,id){
  if(!id||s.recovering)return false;
  s.recovering=true;controls(s);
  try{
   const result=await request(endpoint+'/turn?turn_id='+encodeURIComponent(id));
   if(pendingId!==id||readPending()!==id)return false;
   if(result?.state==='completed'&&result.item?.id===id){
    if(result.item.parent_id&&s.tailId!==result.item.parent_id){
     const data=await readConversation(id);
     if(pendingId!==id||readPending()!==id)return false;
     s.openReports=data.items.slice(0,-1).reverse();s.hasEarlier=data.has_earlier===true;
    }
    showTurn(s,result.item);clearTurn(id);return true;
   }
   if(result?.state==='failed'){
    const why=message(fail(result.code||'INVALID_RESPONSE'));
    s.failedTurn={question:s.pendingQuestion||t('上一次发送','Previous request'),message:why};
    s.status.textContent=t('上次研究未完成，未重复发送。','The last request failed. It was not sent again.');
    if(result.code!=='AI_RESEARCH_TURN_UNCERTAIN'){clearTurn(id);s.pendingQuestion='';s.previewText='';history(s);}
    history(s);return true;
   }
   s.status.textContent=t('上一次研究还未确认完成。可以查询结果，查询不会重新调用模型。','The previous request is not confirmed complete. Checking again does not call the model.');
   if(result?.agent_progress?.rounds)s.status.textContent+=' '+t('研究仍在处理。','Research is in progress.');
  }catch{
   if(pendingId===id)s.status.textContent=t('还无法确认上次结果。先查询结果，不要重复发送。','The previous result is not confirmed yet. Check its result rather than resending.');
  }finally{s.recovering=false;controls(s);}
  return false;
 }
 async function profiles(s,force=false){
  s.profileState='loading';controls(s);s.reload.disabled=true;
  try{
   const m=await meta(force);
   const prior=s.picker.value||s.initialProfile;
   const available=m.profiles.filter(ready);
   const choices=available.map(p=>{const title=typeof p.label==='string'&&p.label.trim()?p.label:p.model;const n=el('option',[title,p.model].filter((v,i,a)=>typeof v==='string'&&v&&a.indexOf(v)===i).join(' · '));n.value=p.id;n.dataset.title=title;n.dataset.detail=p.model===title?'':p.model;return n;});
   s.picker.replaceChildren(...choices);
   s.profileState='loaded';
   if(choices.length){
    s.picker.value=available.some(p=>p.id===prior)?prior:available.some(p=>p.id===m.defaultId)?m.defaultId:available[0].id;
    s.modelNotice.textContent='';
   }else s.modelNotice.textContent=m.profiles.length?t('已保存的模型缺少可用密钥，请检查模型配置。','No key is available for your saved models. Check model settings.'):'';
  }catch{
   s.profileState='failed';s.picker.replaceChildren();
   s.modelNotice.textContent=t('暂时无法加载模型，请重试。','Models are temporarily unavailable. Try again.');
  }finally{controls(s);}
 }
 function privacyControl(){
  const label=t('数据与隐私','Data & privacy');
  const open=button('ⓘ','bp-chat-privacy-trigger');open.setAttribute('aria-label',label);open.title=label;open.setAttribute('aria-haspopup','dialog');
  const modal=el('dialog',null,'bp-chat-privacy-dialog');modal.setAttribute('aria-label',label);
  const close=button(t('关闭','Close'),'bp-chat-review-button');
  modal.append(el('h2',label),
   el('p',t('所选模型会收到你的问题及可用的公开资料。追问时，还可能发送本对话最近三轮的问题原文和回答片段，即使你更换了模型。','The selected model receives your question and available public sources. Follow-ups may include the original questions and answer excerpts from up to three recent turns in this chat, even if you switch models.')),
   el('p',t('草稿附件、标签和关联账户资料不会自动发送给模型。请勿在问题中填写敏感信息。','Draft attachments, labels and linked account data are not automatically sent to the model. Keep sensitive information out of your question.')),
   el('p',t('引用研报资料时，发送所选数据、手动录入的数字和情景假设前会另行确认。模型服务商可能收费。','You will be asked to confirm before sharing selected report data, manually entered figures and scenario assumptions. Your model provider may charge.')),close);
  open.addEventListener('click',()=>modal.showModal());close.addEventListener('click',()=>modal.close());modal.addEventListener('close',()=>{if(open.isConnected)open.focus({preventScroll:true});});
  return {open,modal};
 }
 function create(symbol){
  const section=el('section',null,'bp-ai-research');
  section.setAttribute('aria-label',t('AI 投研','AI research'));
  const composer=el('div',null,'bp-chat-composer'),form=el('form');
  form.id='bp-chat-question-form';
  const qLabel=el('label',t('研究问题','Research question'),'bp-chat-sr'),question=el('textarea');
  qLabel.htmlFor=question.id='bp-research-question';question.maxLength=500;question.rows=2;
  question.placeholder=t('输入研究问题，例如美元走强对出口企业有何影响？','How could a stronger dollar affect exporters?');
  const picker=el('select');picker.id='bp-research-model';
  const modelMenu=researchChoice(picker,t('使用模型','Model profile'),'model');
  const modelChoice=modelMenu.node;
  const reload=button(t('重试加载模型','Retry model list'),'bp-chat-utility');
  const setup=button(t('配置模型','Set up model'),'bp-chat-setup');setup.hidden=true;
  setup.addEventListener('click',()=>{document.querySelector('#rail [data-page="preferences"]')?.click();document.querySelector('[data-settings-tab="models"]')?.click();});
  const modelNotice=el('p',t('正在加载模型…','Loading models…'),'sub');
  modelNotice.setAttribute('role','status');
  const send=el('button',t('发送','Send'),'primary');send.type='submit';send.setAttribute('form',form.id);send.setAttribute('aria-keyshortcuts','Enter');
  send.title=t('Enter 发送 · Alt+Enter 换行','Enter to send · Alt+Enter for a new line');
  question.setAttribute('aria-keyshortcuts','Enter Alt+Enter');
  const status=el('p',null,'sub');status.setAttribute('role','status');
  const area=el('div',null,'bp-chat-transcript'),bar=el('div',null,'bp-chat-bar');
  area.tabIndex=0;area.setAttribute('role','region');area.setAttribute('aria-label',t('投研对话内容','Research conversation'));
  const turnActions=el('div',null,'bp-chat-turn-actions');
  const recoverButton=button(t('查询上次结果','Check last request'),'bp-chat-utility');
  const dismissButton=button(t('不再等待','Stop waiting'),'bp-chat-utility');
  turnActions.append(recoverButton,dismissButton);
  const s={symbol,section,history:area,question,picker,reload,setup,modelChoice,modelMenu,modelNotice,send,status,turnActions,profileState:'loading',items:[],openReports:[],loaded:false,busy:false,reviewPending:new Set(),reviewEdits:new Map(),reviewRevision:0};
  const modePicker=el('select');s.modePicker=modePicker;modePicker.id='bp-research-mode';
  for(const [value,title,detail] of [
   ['auto',t('自动','Auto'),t('按问题选择模式，深度研报需确认','Chooses a mode. Deep reports require confirmation.')],
   ['quick',t('快问','Quick'),t('直接回答，轻量分析','Direct answers, lightweight analysis')],
   ['brief',t('标准研报','Standard report'),t('结合证据，系统分析','Evidence-led, structured analysis')],
   ['report',t('深度研报','Deep report'),t('多轮研究与综合判断','Multi-step research and synthesis')],
  ]){const option=new Option(title,value);option.dataset.title=title;option.dataset.detail=detail;modePicker.append(option);}
  modePicker.value='auto';s.harnessDeep=false;s.modeMenu=researchChoice(modePicker,t('研究模式','Research mode'),'mode');
  s.modeNotice=el('p',null,'sub');s.modeNotice.setAttribute('role','status');
  const modelSlot=el('div',null,'bp-chat-model-slot');modelSlot.append(modelChoice,s.modeMenu.node,setup,reload);
  const study=studyControl(s);modelSlot.append(study.open);
  void request(endpoint+'/capabilities').then(c=>{s.harnessDeep=c.deep===true;controls(s);}).catch(()=>{s.harnessDeep=false;controls(s);});


  const tools=window.MakeResearchTools?.({question});s.tools=tools;
  if(tools?.node){const quick=el('div',null,'bp-chat-quick-tools');quick.append(tools.node);bar.append(quick);bar.classList.add('bp-chat-bar-with-tools');}
  const sendActions=el('div',null,'bp-chat-send-actions');
  s.voice=window.MakeResearchVoice?.({question});
  if(s.voice?.node)sendActions.append(s.voice.node);
  const privacy=privacyControl();
  sendActions.append(privacy.open,send);
  bar.append(modelSlot,sendActions);
  const foot=el('div',null,'bp-chat-foot');
  const historyRange=s.historyRange=el('div',null,'bp-chat-history-range');historyRange.hidden=true;
  historyRange.append(el('span',t('当前仅显示最近 16 轮对话。','Showing the most recent 16 turns.')));
  const historyLink=button(t('历史对话','Open history'),'bp-chat-utility');
  historyLink.addEventListener('click',()=>openHistory(s,historyLink,false));historyRange.append(historyLink);
  foot.append(historyRange,modelNotice,s.modeNotice,status,turnActions);
  form.append(qLabel,question);
  const entry=el('div',null,'bp-chat-entry');entry.append(form);
  if(s.voice?.preview)entry.append(s.voice.preview);
  tools?.bindDropTarget?.(entry);
  if(tools?.tray)entry.append(tools.tray);
  entry.append(bar);composer.append(entry,foot);

  const latestSlot=el('div',null,'bp-chat-latest-slot');
  const latestLabel=t('回到最新','Back to latest');
  const latestAction=s.latestAction=button(null,'bp-chat-latest');latestAction.hidden=true;
  latestAction.setAttribute('aria-label',latestLabel);latestAction.title=latestLabel;
  const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');
  icon.setAttribute('viewBox','0 0 20 20');icon.setAttribute('aria-hidden','true');icon.setAttribute('focusable','false');
  const arrow=document.createElementNS(icon.namespaceURI,'path');arrow.setAttribute('d','M10 4v11m-4-4 4 4 4-4');icon.append(arrow);
  latestAction.append(icon);latestSlot.append(latestAction);
  latestAction.addEventListener('click',()=>{
   area.scrollTop=area.scrollHeight;
   area.focus({preventScroll:true});
   const last=s.railEntries?.at(-1);
   s.railJump=last?{key:last.key,top:area.scrollTop}:null;
   syncTurnRail(s);
   latestState(s);
  });
  area.addEventListener('scroll',()=>latestState(s),{passive:true});

  const reading=el('div',null,'bp-chat-reading');
  s.turnRail=window.MakeTurnRail({
   label:t('本对话各轮','Turns in this conversation'),
   turnLabel:(number,prompt)=>t('第 '+number+' 轮：','Turn '+number+': ')+prompt,
   onNavigate:key=>{
    const target=s.railEntries?.find(entry=>entry.key===key)?.node;
    if(!target?.isConnected)return;
    const box=transcriptScroller(s);
    box.scrollTop+=target.getBoundingClientRect().top-box.getBoundingClientRect().top-12;
    s.railJump={key,top:box.scrollTop};
    s.turnRail.setActive(key);
    latestState(s);
    target.focus({preventScroll:true});
   },
  });
  reading.append(s.turnRail.node,area);
  section.append(reading,latestSlot,composer,previewTools(s),study.modal,privacy.modal);
  recoverButton.addEventListener('click',()=>void recoverTurn(s,pendingId));
  dismissButton.addEventListener('click',()=>{
   if(s.busy||s.recovering||!pendingId)return;
   if(!window.confirm(t('上一次请求可能已计费。不再等待不会取消模型请求，也不会重发。确定清除等待标记？','The previous request may have been billed. Stopping the wait does not cancel or resend it. Clear the pending indicator?')))return;
   clearTurn(pendingId);s.pendingQuestion='';s.previewText='';history(s);s.status.textContent=t('已停止等待，没有发起新请求。','Stopped waiting. No new request was sent.');
  });
  question.addEventListener('input',()=>{status.textContent='';controls(s);});
  picker.addEventListener('change',()=>controls(s));
  modePicker.addEventListener('change',()=>controls(s));
  reload.addEventListener('click',()=>{void profiles(s,true);if(s.symbol)void loadHistory(s,true);});
  const canSend=()=>current===s&&section.isConnected&&!s.busy&&!s.historyOpening&&!pendingId&&!readPending()&&s.profileState==='loaded'&&picker.value&&question.value.trim();
  let composing=false;
  question.addEventListener('compositionstart',()=>{composing=true;});
  question.addEventListener('compositionend',()=>{composing=false;});
  question.addEventListener('keydown',e=>{
   if(e.defaultPrevented||e.key!=='Enter'||composing||e.isComposing||e.keyCode===229)return;
   if(e.ctrlKey||e.metaKey||e.shiftKey)return;
   e.preventDefault();
   if(e.altKey){
    if(question.readOnly)return;
    const {selectionStart:start,selectionEnd:end}=question;
    if(question.value.length-(end-start)>=question.maxLength)return;
    question.setRangeText('\n',start,end,'end');
    question.dispatchEvent(new Event('input',{bubbles:true}));
   }else if(!e.repeat&&canSend()){
    form.requestSubmit(send);
   }
  });
  form.addEventListener('submit',async e=>{
   e.preventDefault();
   if(!canSend())return;
   const profile=profileCache?.profiles.find(p=>p.id===picker.value);
   if(!profile||!ready(profile))return;
   const value=question.value.trim(),parentId=s.tailId??null,revision=profile.model_revision;
   const selectedMode=modePicker.value, attached=selectedMode==='report'?s.study:null;
   let reportMode=selectedMode==='report'?'report':'brief';
   let agentMode=attached?'standard':selectedMode==='quick'?'fast':selectedMode==='report'?'deep':'standard';
   if(agentMode==='deep'&&!s.harnessDeep)return;
   if(attached?.draft.synthetic===true){status.textContent=t('示例资料仅供预览，不会发送给模型。','Example sources are for preview only. Nothing is sent to the model.');return;}
   if(attached&&!window.confirm(t('将 '+attached.draft.symbol+' 的已选公开及录入数字、情景和本轮问题发送给 '+profile.model+'。服务商可能计费。继续？','Send the selected figures, scenarios and question for '+attached.draft.symbol+' to '+profile.model+'? The provider may charge.')))return;
   let turnId=null;
   s.failedTurn=null;
   s.busy=true;question.readOnly=true;
   status.textContent=t('正在查找可用公开资料…','Checking for available public evidence…');controls(s);
   try{
    const hint=(reportMode==='report'||selectedMode==='auto')&&s.freeReport?.quality_meta?.studio_subject||
     (ticker.test(s.freeReport?.symbol??'')?s.freeReport.symbol:ticker.test(s.symbol)?s.symbol:null);
    const result=attached?null:await request(endpoint+'/intent',{question:value,hint,
     report_tools:true,...(selectedMode==='auto'?{agent_auto:true}:{})}).catch(()=>null);
    if(current!==s||!section.isConnected||question.value.trim()!==value||picker.value!==profile.id||modePicker.value!==selectedMode||!profileCache?.profiles.some(p=>p.id===profile.id&&p.model_revision===revision&&ready(p))){
     status.textContent=t('未发送；研究范围或模型已变更。','Not sent. The research scope or model changed.');return;
    }
    if(selectedMode==='auto'&&!attached){
     const recommended=result?.agent_recommendation?.mode;
     agentMode=recommended==='fast'?'fast':recommended==='deep'&&s.harnessDeep?'deep':'standard';
     reportMode=agentMode==='deep'?'report':'brief';
    }
    if(agentMode==='deep'&&!window.confirm(t('深度研报会多次查询资料并综合分析，最多 3 次规划、5 项查询和 1 次报告生成。模型服务商可能计费；未确认费率时，无法保证金额上限。继续？','Deep research can involve up to 3 planning requests, 5 source lookups and 1 final report. The provider may charge, and without a verified tariff there is no confirmed cost cap. Continue?'))){status.textContent=t('已取消，尚未调用模型。','Cancelled before model dispatch.');return;}
    let symbol=result?.status==='education'?'EDUCATION':'GENERAL',symbols=[];
    if(result?.status==='resolved'){
     try{symbols=subjects(result,result.symbol);symbol=result.symbol;}catch{/* optional evidence match is not a send requirement */}
    }
    const automaticGlobal=!attached&&['us_report','macro_report'].includes(result?.status);
   if(agentMode==='fast'&&symbols.length>1){status.textContent=t('快问只支持单一标的，请切换标准研报。','Quick supports one instrument; switch to Standard report.');return;}
    if(reportMode==='report'&&!attached&&!automaticGlobal&&(symbols.length!==1||symbol==='BTC-USDT')){
     status.textContent=t('请明确单只 A 股、美股代码或宏观主题，也可选择已准备的研报资料。本次未发送。','Specify one A-share, US ticker or macro topic, or select prepared sources. Nothing sent.');return;
    }
    turnId=globalThis.crypto?.randomUUID?.().replaceAll('-','');
    if(!persistedId.test(turnId??'')||readPending()||!rememberTurn(turnId)){
     status.textContent=t('无法安全记录本次请求，尚未发送。','Could not safely track this request. Nothing was sent.');return;
    }
    s.pendingQuestion=value;s.previewText='';s.previewStage='evidence';s.agentRound=null;s.jumpLatest=true;
    status.textContent=attached?t('正在撰写 '+attached.draft.symbol+' 深度研报…','Writing '+attached.draft.symbol+' report…'):
     automaticGlobal?t('正在查询公开资料…','Checking public sources…'):symbol==='GENERAL'?t('正在分析问题…','Analyzing your question…'):
     symbol==='EDUCATION'?t('正在整理相关知识…','Preparing an explanation…'):
     (reportMode==='report'?t('深度研究：','Deep research: '):t('研究范围：','Scope: '))+symbols.join(' / ');
    history(s);
    const r=await streamResearch({symbol,symbols,question:value,profile_id:profile.id,turn_id:turnId,mode:reportMode,...(!attached?{agent_mode:agentMode}:{}),...(attached?{research_draft_id:attached.draft_id,research_consent:true}:reportMode==='report'?{report_tools:true}:{}),...(persistedId.test(revision??'')?{model_revision:revision}:{}),...(parentId?{parent_id:parentId}:{})},packet=>{
     if(packet.type==='status'&&['evidence','generating'].includes(packet.stage)){s.previewStage=packet.stage;s.agentRound=Number.isInteger(packet.round)?packet.round:s.agentRound;}
     if(packet.type==='delta'&&typeof packet.text==='string'){
      s.previewStage='generating';
      s.previewText+=packet.text.slice(0,Math.max(0,32000-s.previewText.length));
     }
     queuePending(s);
    });
    if(r?.state==='pending'){
     if(!await recoverTurn(s,turnId))s.previewStage='disconnected';
     return;
    }
    if(r?.item?.id!==turnId||!normalized(r.item,r.item.symbol))throw fail('INVALID_RESPONSE');
    s.pendingQuestion='';question.value='';const row=r.item;
    showTurn(s,row);clearTurn(turnId);
    status.textContent=row.incomplete===true?t('已保存收到的部分，没有自动继续生成。','Saved the partial reply without automatically continuing.'):'';
   }catch(err){
    if(turnId&&pendingId===turnId&&['AI_RESEARCH_INVALID','AI_RESEARCH_DRAFT_UNAVAILABLE','AI_RESEARCH_DRAFT_SCOPE','AI_RESEARCH_BUSY','AI_RESEARCH_STORAGE_FULL','AI_RESEARCH_NOT_FOUND','CROSS_ORIGIN','INVALID_BODY'].includes(err?.code)){
     // Explicit admission rejection is not an unknown-billing transport failure.
     clearTurn(turnId);s.failedTurn={question:value,message:message(err)};
     status.textContent=t('未发起模型调用，草稿已保留。','No model call was made. Draft kept.');
    }else if(turnId&&pendingId===turnId){
     const done=await recoverTurn(s,turnId);
     if(done&&s.freeReport&&!s.failedTurn&&question.value.trim()===value)question.value='';
     if(!done)s.previewStage='disconnected';
    }else if(s.pendingQuestion){
     s.failedTurn={question:s.pendingQuestion,message:message(err)};
     status.textContent=t('草稿已保留。','Draft kept.');
    }else status.textContent=message(err);
   }finally{
    s.busy=false;
    if(s.previewStage!=='disconnected'||!pendingId){s.pendingQuestion='';s.previewText='';}
    question.readOnly=false;controls(s);history(s);
   }
  });
  controls(s);
  return s;
 }
 document.addEventListener('bp:model-profiles-changed',()=>{
  profileCache=null;
  for(const s of states.values())s.refreshProfiles=true;
 });
 document.addEventListener('scroll',event=>{if(current&&event.target===transcriptScroller(current))syncTurnRail(current);},true);
 window.addEventListener('resize',()=>queueTurnRail(current));
 window.addEventListener('storage',e=>{
  if(e.key!==pendingKey)return;
  pendingId=readPending();if(current)controls(current);
 });
 document.addEventListener('bp:research-open-saved-reviews',()=>{
  const trigger=document.querySelector('#brandbar [data-research-header="history"]');
  if(trigger?.isConnected)openHistory(current,trigger,true);
 });
 function startNew(){
  const source=current,host=source?.section.parentElement;
  if(!host)return;
  if(source.historyOpening)return;
  if(source.busy){
   source.status.textContent=t('当前请求仍在处理中。完成后可开始新对话。','The current request is still running. Start a new chat after it finishes.');
   source.status.scrollIntoView({block:'nearest'});
   return;
  }
  if((source.question.value.trim()||source.tools?.hasDraft?.())&&
     !window.confirm(t('新建对话会清除当前未发送的草稿，不会删除已保存记录。继续？','Starting a new chat clears this unsent draft, not saved research. Continue?')))return;
  source.voice?.stop();historySelection=null;
  blank=create('');blank.initialProfile=source.picker.value;
  states.set('',blank);
  host.replaceChildren(blank.section);current=blank;
  history(blank);void profiles(blank);
  host.closest('#body')?.scrollTo({top:0});
  blank.question.focus({preventScroll:true});
 }
 return {stopVoice(){current?.voice?.stop();},action(which,trigger){
  if(!current?.section.isConnected)return;
  if(which==='history')openHistory(current,trigger);
  if(which==='new')startNew();
 },mount(host,symbol){
  if(!host){current?.voice?.stop();current=null;return;}
  if(historySelection)blank=null;
  symbol=blank?'':ticker.test(symbol??'')?symbol:'';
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
  if(current&&current!==s)current.voice?.stop();
  host.append(s.section);current=s;controls(s);latestState(s);
  if(!studyLinkOpened&&persistedId.test(entryStudyId??'')){
   studyLinkOpened=true;void s.loadStudy(entryStudyId);
  }
  if(pendingId&&!s.busy&&!s.recoveryChecked){
   s.recoveryChecked=true;void recoverTurn(s,pendingId);
  }
  if(historySelection?.symbol===s.symbol){s.selectedReport=historySelection.row;history(s);}
 }};
};
