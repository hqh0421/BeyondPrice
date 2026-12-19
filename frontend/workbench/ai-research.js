'use strict';
window.MakeAIResearch=function(){
 const t=window.BPDisplay.tr, endpoint='/api/v1/ai-research';
 const ticker=/^(?:\d{6}\.(?:SH|SZ)|BTC-USDT)$/;
 const unscopedSymbol=symbol=>symbol==='EDUCATION'||symbol==='GENERAL';
 const persistedId=/^[a-f0-9]{32}$/;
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
 let current=null, profileCache=null, profilePending=null, historyDrawer=null, historySelection=null;
 const states=new Map();
 const el=(tag,value,css)=>{const n=document.createElement(tag);if(value!=null)n.textContent=String(value);if(css)n.className=css;return n;};
 const button=(value,css='outline')=>{const n=el('button',value,css);n.type='button';return n;};
 const fail=code=>Object.assign(Error('research'),{code});
 const ready=p=>p.key_configured===true||p.credential==='none';
 async function request(url,body){
  const timeout=body&&url===endpoint?(body.mode==='report'?135000:70000):url===endpoint+'/intent'?2400:body?12000:10000;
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
 function message(e){
  const code=e?.code;
  const modelState=typeof code==='string'?code.replace(/^AI_RESEARCH_MODEL_/,''):'';
  const modelIssues={
   TIMEOUT:t('等待模型回复超时。服务商仍可能记录用量；建议先核对再重发。','The model timed out. The provider may still record usage; check before resending.'),
   AUTH_FAILED:t('模型服务拒绝了认证。请在模型配置里检查密钥或权限。','The model service rejected authentication. Check the key or permissions in model settings.'),
   RATE_LIMITED:t('模型服务限流，建议稍后再试。','The model service is rate limited. Try again later.'),
   NOT_FOUND:t('服务未找到配置的模型 ID。','The service did not recognize the configured model ID.'),
   MISSING_KEY:t('当前模型没有可用密钥。','No usable key is configured for this model.'),
   ENDPOINT_ERROR:t('模型生成接口失败，请在模型配置中查看连接。','The generation endpoint failed. Check the connection in model settings.'),
   UNREACHABLE:t('暂时连不上模型服务。','The model service is temporarily unreachable.'),
   BLOCKED:t('模型地址未通过本机的网络安全校验。','The model endpoint did not pass the local network safety checks.'),
   BUSY:t('模型连接正在处理其他请求。','The model connection is busy with other requests.'),
   EMPTY_RESPONSE:t('模型服务返回了结果，但没有可显示的正文。建议先核对用量。','The service returned a result without visible text. Check usage before resending.'),
   TRUNCATED_RESPONSE:t('模型返回的正文不完整，未作为报告保存。建议先核对用量。','The reply was incomplete and was not saved as a report. Check usage before resending.'),
   UNSUPPORTED:t('模型服务返回了无法识别的格式，未作为报告保存。','The reply format was not supported, so it was not saved as a report.'),
  };
  if(typeof code==='string'&&code.startsWith('AI_RESEARCH_MODEL_')&&Object.hasOwn(modelIssues,modelState))return modelIssues[modelState];
  if(code==='AI_RESEARCH_TURN_UNCERTAIN')return t('无法确认模型是否已处理这次请求，未再调用模型。','The model may already have processed this request. It was not replayed.');
  if(e?.name==='TimeoutError'||e?.name==='TypeError')return t('连接中断，暂不能确认模型是否收到请求。先查看历史和用量，避免重复发送。','The connection was interrupted. Check history and usage before resending; the model may already have received the request.');
  if(code&&/MODEL.*(?:NOT_CONFIGURED|INVALID|MISSING|UNAVAILABLE)|PROFILE/.test(code))return t('没有收到可用的模型回复。问题已保留，未自动重试。','No usable model reply was received. Your question was kept and was not retried.');
  if(code==='AI_RESEARCH_INVALID_RESULT')return t('模型返回了内容，但未通过本机报告校验。结果未保存，建议先核对用量。','The model returned content, but the report failed local validation. It was not saved; check usage before resending.');
  if(code&&/EVIDENCE|NO_DATA/.test(code))return t('没有取得所需的公开依据，未生成报告。','No verifiable public evidence was available. No report was generated.');
  if(code&&/LIMIT|BUSY/.test(code))return t('研究暂时繁忙，请稍后再试。','Research is busy. Please try again later.');
  return t('未获得可核对的报告。之前的研究仍可查看。','No verifiable report was returned. Earlier reports remain available.');
 }
 function traceLabel(item){
  if(item==='mode:institutional_report')return t('模式 · 机构级深度研报','Mode · Institutional report');
  if(item==='planner:model')return t('规划 · 模型选择证据工具','Planner · Model selected tools');
  if(item==='planner:fallback')return t('规划 · 规则选择证据工具','Planner · Rule fallback');
  if(item==='ledger:replan')return t('复核 · 进度账本触发第二轮补查','Ledger · Round-2 follow-up triggered');
  if(item==='ledger:fallback_gap')return t('复核 · 规则补查关键缺口','Ledger · Gap follow-up triggered');
  if(item==='ledger:sufficient')return t('复核 · 证据充分','Ledger · Evidence sufficient');
  const [tool,symbol,state]=item.split(':');
  const actions={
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
  if(symbol==='GLOBAL'&&tool==='macro_context'||symbol==='CN_A_INDEX'&&tool==='index_snapshot'||symbol==='CN_A'&&tool==='sector_strength')return [t(...actions[tool]),t(...statuses[state])].join(' · ');
  return ticker.test(symbol??'')?[symbol,t(...actions[tool]),t(...statuses[state])].join(' · '):'';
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
 function renderAnswer(container,text){
  const lines=String(text??'').split(/\r?\n/).slice(0,400);
  let list=null;
  const closeList=()=>{if(list){container.append(list);list=null;}};
  for(const raw of lines){
   const line=raw.trim();
   if(!line){closeList();continue;}
   if(line.startsWith('### ')){closeList();container.append(el('h4',line.slice(4),'bp-report-h4'));}
   else if(line.startsWith('## ')){closeList();container.append(el('h3',line.slice(3),'bp-report-h3'));}
   else if(line.startsWith('# ')){closeList();container.append(el('h2',line.slice(2),'bp-report-h2'));}
   else if(/^[-*•]\s+/.test(line)){
    if(!list){list=el('ul',null,'bp-report-ul');}
    const li=el('li');appendInline(li,line.replace(/^[-*•]\s+/,''));list.append(li);
   }else{
    closeList();
    const p=el('p');appendInline(p,line);container.append(p);
   }
  }
  closeList();
 }
 function renderAnalystPack(pack){
  if(!pack||typeof pack!=='object')return null;
  const wrap=el('section',null,'bp-analyst-pack');
  const val=pack.valuation_scenarios;
  if(val&&Array.isArray(val.methods)&&val.methods.length){
   const block=el('div',null,'bp-ap-block');
   block.append(el('h3',t('三档情景估值测算（非单一目标价）','Scenario Valuation (Not a Target Price)'),'bp-ap-title'));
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
   if(fin.ocf_to_net_profit)kpis.push([t('净现比','OCF/NI'),fin.ocf_to_net_profit,fin.period_end||'']);
   if(fin.roe_period_pct)kpis.push(['ROE',fin.roe_period_pct+'%',fin.period_end||'']);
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
 function buildMarkdown(row){
  const lines=['# BeyondPrice 投研报告 · '+row.symbol,'','> 报告编号：'+row.id,'','> 生成时间：'+(row.created_at||''),'','> 模型：'+(row.model||''),'','> 问题：'+row.question,''];
  const qm=row.quality_meta;
  if(qm){
   lines.push('**质量摘要**：模式 `'+(qm.mode||'')+'` · 引用 `'+(qm.cited_evidence??0)+'/'+(qm.total_evidence??0)+'`'+(qm.coverage_score?' · 维度覆盖 `'+qm.coverage_score+'`':'')+(qm.cross_verified?' · 双源核验一致':''),'');
  }
  const val=row.analyst_pack?.valuation_scenarios;
  if(val?.methods?.length){
   lines.push('## 三档情景估值测算（非目标价）','');
   for(const m of val.methods){
    lines.push('### '+m.method+'（基准现价 '+val.current_price_cny+' CNY）','');
    lines.push('| 情景 | 假设倍数 | 隐含估值 (CNY) | 相对现价 |','| --- | --- | --- | --- |');
    for(const r of m.scenarios||[])lines.push('| '+r.scenario+' | '+r.multiple_assumption+'× | '+r.implied_value_cny+' | '+(Number(r.vs_current_pct)>0?'+':'')+r.vs_current_pct+'% |');
    lines.push('',m.formula+'；'+m.basis_note,'');
   }
  }
  lines.push(row.answer,'');
  if(Array.isArray(row.analyst_pack?.falsification_triggers)&&row.analyst_pack.falsification_triggers.length){
   lines.push('## 证伪跟踪清单','');
   for(const tg of row.analyst_pack.falsification_triggers)lines.push('- **['+tg.dimension+']** '+tg.condition+' — '+tg.meaning);
   lines.push('');
  }
  if(row.evidence?.length){
   lines.push('## 证据附录','','| ID | 指标 | 来源 | 时间 | 值 |','| --- | --- | --- | --- | --- |');
   for(const e of row.evidence)lines.push('| '+e.id+' | '+String(e.label||'').replace(/\|/g,'/')+' | '+String(e.source||'').replace(/\|/g,'/')+' | '+String(e.as_of||'')+' | '+String(e.value||'').replace(/[\r\n|]/g,' ').slice(0,220)+' |');
   lines.push('');
  }
  lines.push('---','','*免责声明：本报告基于公开数据与公式测算生成，仅供研究参考，不构成单一目标价或个性化投资建议。*');
  return lines.join('\n');
 }
 function downloadMarkdown(row){
  const day=String(row.created_at||new Date().toISOString()).slice(0,10);
  const blob=new Blob([buildMarkdown(row)],{type:'text/markdown;charset=utf-8'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');
  a.href=url;a.download='BeyondPrice-'+row.symbol+'-'+day+'.md';
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),4000);
 }
 function printReport(row){
  const win=window.open('','_blank','noopener,noreferrer,width=900,height=720');
  if(!win)return;
  const doc=win.document;
  doc.open();
  doc.write('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>BeyondPrice '+row.symbol+'</title><style>body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;color:#111;max-width:800px;margin:28px auto;padding:0 24px;line-height:1.65;font-size:13.5px}h1{font-size:20px;border-bottom:2px solid #111;padding-bottom:8px}h2{font-size:15px;margin-top:20px;border-left:3px solid #111;padding-left:8px}h3,h4{font-size:13.5px;margin:12px 0 4px}table{width:100%;border-collapse:collapse;margin:10px 0;font-size:12.5px}th,td{border:1px solid #d4d4d4;padding:6px 8px;text-align:left}th{background:#f5f5f5}.meta{color:#555;font-size:12px;margin-bottom:14px}.foot{margin-top:24px;border-top:1px solid #ddd;padding-top:8px;color:#666;font-size:11.5px}</style></head><body></body></html>');
  doc.close();
  const body=doc.body;
  body.append(el('h1','BeyondPrice 投研报告 · '+row.symbol));
  body.append(el('p','报告编号：'+row.id+' · 生成时间：'+(row.created_at||'')+' · 模型：'+(row.model||''),'meta'));
  const packNode=renderAnalystPack(row.analyst_pack);
  if(packNode)body.append(packNode);
  const ans=el('div');renderAnswer(ans,row.answer);body.append(ans);
  body.append(el('p','免责声明：本报告基于公开数据与公式测算生成，仅供研究参考，不构成单一目标价或个性化投资建议。','foot'));
  win.focus();setTimeout(()=>win.print(),250);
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
  const metaParts=[isDeep?t('深度研报','Institutional report'):t('AI 研究员','Research assistant'),scope,row.model,when];
  if(qm?.coverage_score)metaParts.push(t('覆盖 ','Coverage ')+qm.coverage_score);
  if(typeof qm?.cited_evidence==='number'&&typeof qm?.total_evidence==='number')metaParts.push(t('引用 ','Cited ')+qm.cited_evidence+'/'+qm.total_evidence);
  if(qm?.cross_verified===true)metaParts.push(t('双源核验一致','Cross-verified'));
  d.append(el('p',metaParts.filter(v=>typeof v==='string'&&v).join(' · '),'bp-chat-response-meta'));
  if(row.incomplete===true)d.append(el('p',t('回复未完成：模型达到了输出上限。以下为已收到的正文。','Incomplete reply: the model reached its output limit. Only the text received so far is shown.'),'bp-research-incomplete'));
  const packNode=renderAnalystPack(row.analyst_pack);
  if(packNode)d.append(packNode);
  const answer=el('div',null,'bp-research-answer');
  renderAnswer(answer,row.answer);
  d.append(answer);
  if(row.evidence.length){
   const ev=el('details',null,'bp-research-evidence');
   ev.append(el('summary',t('查看引用依据','View cited evidence')));
   const list=el('ul');
   for(const e of row.evidence.slice(0,20)){
    if(!e||typeof e!=='object'||typeof e.id!=='string'||typeof e.label!=='string')continue;
    const item=el('li');
    item.append(el('b','['+e.id+'] '+e.label));
    if(e.kind==='announcement_provider_interpretation'&&typeof e.value==='string'){
     try{
      const content=JSON.parse(e.value);
      if(typeof content?.title==='string')item.append(el('p',content.title));
      if(typeof content?.report_period==='string'&&content.report_period)item.append(el('small',t('报告期：','Reporting period: ')+content.report_period,'sub'));
      if(Array.isArray(content?.interpretation))for(const point of content.interpretation.slice(0,3)){
       if(typeof point?.title==='string'&&typeof point?.content==='string')item.append(el('p',point.title+'：'+point.content));
      }
     }catch{item.append(el('p',e.value));}
    }else if(typeof e.value==='string'||typeof e.value==='number')item.append(el('p',e.value));
    const facts=[ticker.test(e.symbol??'')?e.symbol:'',e.source,e.as_of,e.kind].filter(v=>typeof v==='string'&&v);
    if(facts.length)item.append(el('small',facts.join(' · '),'sub'));
    if(['announcement_index','announcement_provider_interpretation'].includes(e.kind)&&
       typeof e.document_id==='string'&&/^[0-9]{1,24}$/.test(e.document_id)&&
       typeof e.as_of==='string'&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(e.as_of)&&
       e.source==='HiThink Financial-API'&&
       e.source_url==='https://news.10jqka.com.cn/field/sn/'+e.as_of.replaceAll('-','')+'/'+e.document_id+'.shtml'){
     const link=el('a',t('打开同花顺公告页','Open filing on HiThink'));
     link.href=e.source_url;link.target='_blank';link.rel='noopener noreferrer';const linkRow=el('p');linkRow.append(link);item.append(linkRow);
    }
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
   const exportMd=button(t('导出 Markdown','Export MD'),'bp-chat-review-button');
   exportMd.addEventListener('click',()=>downloadMarkdown(row));
   const exportPdf=button(t('打印 / 存 PDF','Print / PDF'),'bp-chat-review-button');
   exportPdf.addEventListener('click',()=>printReport(row));
   const status=el('small',null,'sub');status.dataset.reviewStatus='';status.setAttribute('role','status');
   review.addEventListener('click',()=>void changeReview(s,row));
   actions.append(review,exportMd,exportPdf,status);d.append(actions);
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
  const emptyState=!records.length&&!s.latest&&!s.freeReport&&!s.pendingQuestion&&!s.failedTurn;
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
  if(s.freeReport)s.history.append(report(s,s.freeReport));
  if(s.pendingQuestion){
   const pending=el('article',null,'bp-research-turn');
   pending.append(el('p',s.pendingQuestion,'bp-chat-user'),el('p',t('正在读取公开依据并生成…','Fetching public evidence and generating…'),'sub'));
   s.history.append(pending);
  }
  if(s.failedTurn){
   const failure=el('article',null,'bp-research-turn');
   const failedMessage=el('div',null,'bp-research-report bp-research-failure');
   failedMessage.append(el('strong',t('本次未收到回复','No reply received')),el('p',s.failedTurn.message,'sub'));
   failure.append(el('p',s.failedTurn.question,'bp-chat-user'),failedMessage);
   s.history.append(failure);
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
 function openHistory(s,trigger,savedOnly){
  historyDrawer??=window.MakeResearchHistory?.({onSelect:row=>{
   if(!row||!(ticker.test(row.symbol)||unscopedSymbol(row.symbol))||!normalized(row,row.symbol))return;
   if(unscopedSymbol(row.symbol)&&current){
    const active=current;active.freeReport=row;history(active);
    const item=[...active.history.querySelectorAll('[data-research-id]')].find(n=>n.dataset.researchId===row.id);
    item?.focus({preventScroll:true});item?.scrollIntoView({block:'nearest'});
    return;
   }
   historySelection={symbol:row.symbol,id:row.id,row};
   if(current?.symbol===row.symbol){current.selectedReport=row;history(current);}
   else document.dispatchEvent(new CustomEvent('bp:research-select-history',{detail:{symbol:row.symbol,id:row.id}}));
  }});
  if(historyDrawer){s.section.append(historyDrawer.node);historyDrawer.open(trigger,savedOnly);}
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
  s.send.disabled=s.busy||!!pendingId||loading||!available||!s.question.value.trim();
  s.send.textContent=s.busy?t('研究中…','Researching…'):t('发送','Send');
  s.reload.disabled=s.busy;
  s.voice?.setBusy(s.busy);
  s.turnActions.hidden=!pendingId||s.busy;
  s.turnActions.querySelectorAll('button').forEach(b=>b.disabled=!!s.recovering);
 }
 function showTurn(s,row){
  if(!(ticker.test(row?.symbol??'')||unscopedSymbol(row?.symbol))||!normalized(row,row.symbol))throw fail('INVALID_RESPONSE');
  s.failedTurn=null;s.freeReport=row;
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
   if(result?.state==='completed'&&result.item?.id===id){showTurn(s,result.item);clearTurn(id);return true;}
   if(result?.state==='failed'){
    const why=message(fail(result.code||'INVALID_RESPONSE'));
    s.failedTurn={question:s.pendingQuestion||t('上一次发送','Previous request'),message:why};
    s.status.textContent=t('已查到失败结果，没有重新调用模型。','Failure recovered; the model was not called again.');
    if(result.code!=='AI_RESEARCH_TURN_UNCERTAIN')clearTurn(id);
    history(s);return true;
   }
   s.status.textContent=t('上一次研究还未确认完成。可以查询结果，查询不会重新调用模型。','The previous request is not confirmed complete. Checking again does not call the model.');
  }catch{
   if(pendingId===id)s.status.textContent=t('还无法确认上次结果。先查询结果，不要重复发送。','The previous result is not confirmed yet. Check its result rather than resending.');
  }finally{s.recovering=false;controls(s);}
  return false;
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
  question.placeholder=t('问公司、行业、大盘或宏观，例如：美元走强通常会影响什么？','Ask about companies, industries, markets or the economy. What does a stronger dollar usually affect?');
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
  const area=el('div',null,'bp-chat-transcript'),bar=el('div',null,'bp-chat-bar');
  const turnActions=el('div',null,'bp-chat-turn-actions');
  const recoverButton=button(t('查询上次结果','Check last request'),'bp-chat-utility');
  const dismissButton=button(t('不再等待','Stop waiting'),'bp-chat-utility');
  turnActions.append(recoverButton,dismissButton);
  const s={symbol,section,history:area,question,picker,reload,setup,modelChoice,modelNotice,send,status,turnActions,profileState:'loading',items:[],loaded:false,busy:false,reviewPending:new Set(),reviewEdits:new Map(),reviewRevision:0};
  const modeLabel=el('label',t('输出模式','Output mode'),'bp-chat-sr'),modePicker=el('select','bp-research-mode-select');
  modeLabel.htmlFor=modePicker.id='bp-research-mode';
  modePicker.className='bp-research-mode-select';
  modePicker.append(new Option(t('简报','Brief'),'brief'),new Option(t('深度研报','Full report'),'report'));
  const modelSlot=el('div',null,'bp-chat-model-slot');modelSlot.append(modelChoice,modeLabel,modePicker,setup,reload);
  const tools=window.MakeResearchTools?.({question});s.tools=tools;
  if(tools?.node){const quick=el('div',null,'bp-chat-quick-tools');quick.append(tools.node);bar.append(quick);bar.classList.add('bp-chat-bar-with-tools');}
  const sendActions=el('div',null,'bp-chat-send-actions');
  s.voice=window.MakeResearchVoice?.({question});
  if(s.voice?.node)sendActions.append(s.voice.node);
  sendActions.append(send);
  bar.append(modelSlot,sendActions);
  const foot=el('div',null,'bp-chat-foot');
  foot.append(el('p',t('将问题和可用的公开资料发给所选模型，不发送附件或账户信息。','Sends your question and any available public evidence to the selected model, not attachments or account details.'),'bp-chat-privacy'),modelNotice,status,turnActions);
  form.append(qLabel,question);
  const entry=el('div',null,'bp-chat-entry');entry.append(form);
  if(s.voice?.preview)entry.append(s.voice.preview);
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
  recoverButton.addEventListener('click',()=>void recoverTurn(s,pendingId));
  dismissButton.addEventListener('click',()=>{
   if(s.busy||s.recovering||!pendingId)return;
   if(!window.confirm(t('上一次请求可能已计费。不再等待不会取消模型请求，也不会重发。确定清除等待标记？','The previous request may have been billed. Stopping the wait does not cancel or resend it. Clear the pending indicator?')))return;
   clearTurn(pendingId);s.status.textContent=t('已停止等待，没有发起新请求。','Stopped waiting. No new request was sent.');
  });
  question.addEventListener('input',()=>{status.textContent='';controls(s);});
  picker.addEventListener('change',()=>controls(s));
  reload.addEventListener('click',()=>{void profiles(s,true);if(s.symbol)void loadHistory(s,true);});
  const canSend=()=>current===s&&section.isConnected&&!s.busy&&!pendingId&&!readPending()&&s.profileState==='loaded'&&picker.value&&question.value.trim();
  question.addEventListener('keydown',e=>{if(!e.isComposing&&e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();form.requestSubmit();}});
  form.addEventListener('submit',async e=>{
   e.preventDefault();
   if(!canSend())return;
   const profile=profileCache?.profiles.find(p=>p.id===picker.value);
   if(!profile||!ready(profile))return;
   const value=question.value.trim();let turnId=null;
   s.failedTurn=null;
   s.busy=true;question.readOnly=true;
   status.textContent=t('正在查找可用公开资料…','Checking for available public evidence…');controls(s);
   try{
    const result=await request(endpoint+'/intent',{question:value,hint:ticker.test(s.symbol)?s.symbol:null}).catch(()=>null);
    if(current!==s||!section.isConnected||question.value.trim()!==value||picker.value!==profile.id||!profileCache?.profiles.some(p=>p.id===profile.id&&ready(p))){
     status.textContent=t('未发送；研究范围或模型已变更。','Not sent. The research scope or model changed.');return;
    }
    let symbol=result?.status==='education'?'EDUCATION':'GENERAL',symbols=[];
    if(result?.status==='resolved'){
     try{symbols=subjects(result,result.symbol);symbol=result.symbol;}catch{/* optional evidence match is not a send requirement */}
    }
    turnId=globalThis.crypto?.randomUUID?.().replaceAll('-','');
    if(!persistedId.test(turnId??'')||readPending()||!rememberTurn(turnId)){
     status.textContent=t('无法安全记录本次请求，尚未发送。','Could not safely track this request. Nothing was sent.');return;
    }
    s.pendingQuestion=value;
    const reportMode=modePicker.value==='report'?'report':'brief';
    status.textContent=symbol==='GENERAL'?t('开放研究 · 交给模型分析','Open research · analyzing with model'):
     symbol==='EDUCATION'?t('投教问题 · 不发送标的证据','Investor education · no instrument evidence'):
     (reportMode==='report'?t('深度研报 · 全维度取证 + 量化测算：','Full report · quant + multi-source: '):t('研究范围：','Scope: '))+symbols.join(' / ');
    history(s);
    const r=await request(endpoint,{symbol,symbols,question:value,profile_id:profile.id,turn_id:turnId,mode:reportMode});
    if(r?.state==='pending'){await recoverTurn(s,turnId);return;}
    if(r?.item?.id!==turnId||!normalized(r.item,r.item.symbol))throw fail('INVALID_RESPONSE');
    s.pendingQuestion='';question.value='';const row=r.item;
    showTurn(s,row);clearTurn(turnId);
    status.textContent=row.incomplete===true?t('已保存收到的部分，没有自动继续生成。','Saved the partial reply without automatically continuing.'):t('本次研究已保存，不构成投资建议。','This research was saved. It is not investment advice.');
   }catch(err){
    if(turnId&&pendingId===turnId){
     const done=await recoverTurn(s,turnId);
     if(done&&s.freeReport&&!s.failedTurn&&question.value.trim()===value)question.value='';
    }else if(s.pendingQuestion){
     s.failedTurn={question:s.pendingQuestion,message:message(err)};
     status.textContent=t('草稿已保留。','Draft kept.');
    }else status.textContent=message(err);
   }finally{s.busy=false;s.pendingQuestion='';question.readOnly=false;controls(s);history(s);}
  });
  controls(s);
  return s;
 }
 document.addEventListener('bp:model-profiles-changed',()=>{
  profileCache=null;
  for(const s of states.values())s.refreshProfiles=true;
 });
 window.addEventListener('storage',e=>{
  if(e.key!==pendingKey)return;
  pendingId=readPending();if(current)controls(current);
 });
 document.addEventListener('bp:research-open-saved-reviews',()=>{
  const trigger=current?.section.querySelector('.bp-chat-history-trigger');
  if(trigger?.isConnected)openHistory(current,trigger,true);
 });
 return {mount(host,symbol){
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
  if(current&&current!==s)current.voice?.stop();
  host.append(s.section);current=s;controls(s);
  if(pendingId&&!s.busy&&!s.recoveryChecked){
   s.recoveryChecked=true;void recoverTurn(s,pendingId);
  }
  if(historySelection?.symbol===s.symbol){s.selectedReport=historySelection.row;history(s);}
 }};
};
