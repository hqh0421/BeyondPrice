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
 let current=null, blank=null, profileCache=null, profilePending=null, historyDrawer=null, historySelection=null;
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
  const modelState=typeof code==='string'?code.replace(/^AI_RESEARCH_MODEL_/,''):'';
  const modelIssues={
   TIMEOUT:t('等待模型回复超时。服务商仍可能记录用量；建议先核对再重发。','The model timed out. The provider may still record usage; check before resending.'),
   AUTH_FAILED:t('模型服务拒绝了认证。请在模型配置里检查密钥或权限。','The model service rejected authentication. Check the key or permissions in model settings.'),
   RATE_LIMITED:t('模型服务限流，建议稍后再试。','The model service is rate limited. Try again later.'),
   NOT_FOUND:t('服务未找到配置的模型 ID。','The service did not recognize the configured model ID.'),
   MISSING_KEY:t('当前模型没有可用密钥。','No usable key is configured for this model.'),
   ENDPOINT_ERROR:t('模型生成接口失败，请在模型配置中查看连接。','The generation endpoint failed. Check the connection in model settings.'),
   UNREACHABLE:t('暂时连不上模型服务。','The model service is temporarily unreachable.'),
   BLOCKED:t('模型地址未通过本机网络安全校验，未发送模型请求。请检查地址或 DNS，重复验证不会解除安全限制。','The model endpoint failed local network safety checks. No model request was sent. Check the endpoint or DNS; repeated tests do not remove the safety restriction.'),
   DNS_FAKE_IP:t('DNS 返回虚拟地址，未发送模型请求。若这是公网模型，请在模型配置查看公网 DNS 直连选项；部署侧凭据由部署允许清单管理。','DNS returned a virtual address. No model request was sent. For a public model, check public DNS direct connection in model settings; deployment credentials use the deployment allowlist.'),
   DNS_UNAVAILABLE:t('模型域名暂时无法解析，未发送模型请求。请稍后重试或检查 DNS。','Model DNS is temporarily unavailable. No model request was sent. Try later or check DNS.'),
   CONTEXT_INVALID:t('所选上下文已超过当前模型配置，请重新选择。','The selected context exceeds the current model configuration. Choose again.'),
   CONTEXT_INPUT_LIMIT:t('问题与必要证据超出安全输入预算，未发送最终生成请求。请增大已确认的上下文范围或缩小问题。','Question and required evidence exceeded the conservative input budget. No final generation request was sent. Select a larger confirmed context or narrow the question.'),
   CONTEXT_EXCEEDED:t('服务商拒绝了上下文长度，请核对模型实际限制。未自动重试。','The provider rejected the context length. Check the actual model limits. Nothing was retried.'),
   PROFILE_CHANGED:t('模型配置已变更；未发送最终生成请求。请重新选择模型或刷新配置。','The model configuration changed. No final generation request was sent. Select the model again or reload settings.'),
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
  if(code==='AI_RESEARCH_STORAGE_FULL')return t('本机投研容量已满或被未确认任务占用，本次未调用模型。','Research storage is full or reserved by an unconfirmed request. No model was called for this request.');
  if(code&&/LIMIT|BUSY/.test(code))return t('研究暂时繁忙，请稍后再试。','Research is busy. Please try again later.');
  return t('未获得可核对的报告。之前的研究仍可查看。','No verifiable report was returned. Earlier reports remain available.');
 }
 function traceLabel(item){
  if(item==='mode:institutional_report')return t('模式 · 机构级深度研报','Mode · Institutional report');
  if(item==='planner:model')return t('规划 · 模型选择证据工具','Planner · Model selected tools');
  if(item==='planner:fallback')return t('规划 · 规则选择证据工具','Planner · Rule fallback');
  if(item==='ledger:replan')return t('复核 · 进度账本触发第二轮补查','Ledger · Round-2 follow-up triggered');
  if(item==='ledger:fallback_gap')return t('复核 · 规则补查关键缺口','Ledger · Gap follow-up triggered');
  if(item==='ledger:sufficient')return t('复核 · 无进一步补查','No further lookups');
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
 function reportNotes(review){
  if(!review)return [];
  const notes=[t('研究草稿 · 未核验分部经营数据、同业估值、公司指引或市场一致预期。','Research draft · Segment data, peers, guidance and consensus are unverified.')];
  if(!review.aligned)notes.push(t('缺同源同期三表。','No aligned statements from one source.'));
  if(!review.bridge)notes.push(t('缺可拆解的连续年度利润表。','No comparable annual profit bridge.'));
  if(review.missing_sections?.length)notes.push(t('未匹配章节标题 ','Unmatched headings ')+review.missing_sections.join('、')+'。');
  if(review.uncited_count)notes.push(t('含数字但未见同行引用的正文行数 ','Numeric lines without inline citations ')+review.uncited_count+t('，请核对行号 ',' · Check lines ')+review.uncited_numeric_lines.join(', ')+t('（最多列十二行）。',' (first twelve).'));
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
 function buildMarkdown(row){
  const lines=['# BeyondPrice 投研报告 · '+row.symbol,'','> 报告编号：'+row.id,'','> 生成时间：'+(row.created_at||''),'','> 模型：'+(row.model||''),'','> 问题：'+row.question,''];
  const qm=row.quality_meta;
  if(qm){
   lines.push('**质量摘要**：模式 `'+(qm.mode||'')+'` · 引用 `'+(qm.cited_evidence??0)+'/'+(qm.total_evidence??0)+'`'+(qm.coverage_score?' · 维度覆盖 `'+qm.coverage_score+'`':'')+(qm.cross_verified?' · 双源核验一致':''),'');
  }
  for(const note of reportNotes(qm?.report_review))lines.push('> '+note,'');
  const bridge=bridgeTable(row.analyst_pack?.annual_bridge);
  if(bridge){
   lines.push('## '+bridge.title,'','| '+bridge.head.join(' | ')+' |','| '+bridge.head.map(()=>'---').join(' | ')+' |');
   for(const cells of bridge.body)lines.push('| '+cells.join(' | ')+' |');
   lines.push('',bridge.note,'');
  }
  const val=row.analyst_pack?.valuation_scenarios;
  if(val?.methods?.length){
   lines.push('## 静态倍数敏感性（非盈利预测或目标价）','');
   for(const m of val.methods){
    lines.push('### '+m.method+'（基准现价 '+val.current_price_cny+' CNY）','');
    lines.push('| 情景 | 假设倍数 | 隐含估值 (CNY) | 相对现价 |','| --- | --- | --- | --- |');
    for(const r of m.scenarios||[])lines.push('| '+r.scenario+' | '+r.multiple_assumption+'× | '+r.implied_value_cny+' | '+(Number(r.vs_current_pct)>0?'+':'')+r.vs_current_pct+'% |');
    lines.push('',m.formula+'；'+m.basis_note,'');
   }
  }
  if(row.incomplete)lines.push('> 回复未完成：服务商返回长度停止，未自动续写。','');
  if(row.generation_limits?.requested_output_tokens)lines.push('> '+budgetText(row.generation_limits),'');
  lines.push(row.answer,'');
  if(Array.isArray(row.analyst_pack?.falsification_triggers)&&row.analyst_pack.falsification_triggers.length){
   lines.push('## 证伪跟踪清单','');
   for(const tg of row.analyst_pack.falsification_triggers)lines.push('- **['+tg.dimension+']** '+tg.condition+' — '+tg.meaning);
   lines.push('');
  }
  if(row.evidence?.length){
   lines.push('## 证据附录','','| ID | 指标 | 来源 | 时间 | 值 |','| --- | --- | --- | --- | --- |');
   for(const e of row.evidence)lines.push('| '+e.id+' | '+String(e.label||'').replace(/\|/g,'/')+' | '+String(e.source||'').replace(/\|/g,'/')+' | '+String(e.as_of||'')+' | '+String(e.value||'').replace(/[\r\n|]/g,' ')+' |');
   lines.push('');
  }
  lines.push('---','','*免责声明：本记录仅供研究参考。请依照正文中的证据和数据范围核对信息。*');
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
 function printReport(row,reportNode){
  const win=window.open('','_blank','width=900,height=720');
  if(!win)return;
  win.opener=null;
  const doc=win.document;
  doc.title='BeyondPrice '+row.symbol;
  doc.documentElement.lang=document.documentElement.lang;
  const css=doc.createElement('link');
  css.rel='stylesheet';css.href=new URL('/workbench/ai-tools.css',location.origin).href;
  const body=doc.body;
  body.append(el('h1','BeyondPrice 投研报告 · '+row.symbol));
  body.append(el('p','报告编号：'+row.id+' · 生成时间：'+(row.created_at||'')+' · 模型：'+(row.model||''),'meta'));
  const copy=reportNode.cloneNode(true);
  copy.querySelector('.bp-chat-review-action')?.remove();
  for(const node of copy.querySelectorAll('details'))node.open=true;
  for(const link of copy.querySelectorAll('.bp-research-citation'))link.replaceWith(doc.createTextNode(link.textContent));
  body.append(copy);
  body.append(el('p','免责声明：本记录仅供研究参考。请依照正文中的证据和数据范围核对信息。','foot'));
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
  const metaParts=[isDeep?t('深度研报','Institutional report'):t('AI 研究员','Research assistant'),scope,row.model,when];
  if(qm?.coverage_score)metaParts.push(t('覆盖 ','Coverage ')+qm.coverage_score);
  if(typeof qm?.cited_evidence==='number'&&typeof qm?.total_evidence==='number')metaParts.push(t('引用 ','Cited ')+qm.cited_evidence+'/'+qm.total_evidence);
  if(qm?.cross_verified===true)metaParts.push(t('双源核验一致','Cross-verified'));
  d.append(el('p',metaParts.filter(v=>typeof v==='string'&&v).join(' · '),'bp-chat-response-meta'));
  if(row.incomplete===true)d.append(el('p',t('回复未完成：服务商因长度限制停止，以下保留已收到的正文。','Incomplete reply: the provider stopped at a length limit. Received text is preserved.'),'bp-research-incomplete'));
  if(row.generation_limits?.requested_output_tokens)d.append(el('p',budgetText(row.generation_limits),'sub bp-research-budget'));
  if(row.notification_state==="queue_unavailable")d.append(el("p",t("投研结果已保存，但本次消息提醒未能排队。","Research saved, but the notification could not be queued."),"bp-research-incomplete"));
  const notes=reportNotes(qm?.report_review);
  if(notes.length)d.append(el('p',notes.join(' '),'bp-report-notes'));
  const packNode=renderAnalystPack(row.analyst_pack);
  if(packNode)d.append(packNode);
  const answer=el('div',null,'bp-research-answer');
  const factsById=new Map();
  for(const fact of row.evidence.slice(0,20)){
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
  d.append(answer);
  if(factsById.size){
   const ev=evidenceDetails=el('details',null,'bp-research-evidence');
   ev.append(el('summary',t('本次证据快照','Evidence saved with this answer')+' · '+cited.size+'/'+factsById.size+' '+t('条在正文引用','cited')));
   ev.append(el('p',t('以下是当时保存的资料，不是当前行情。引用编号只指向资料，不代表结论已经核实。','These are the original saved observations, not current data. A citation points to a source; it does not verify the claim.'),'sub'));
   const referenced=el('ul'), background=el('ul');
   for(const [id,e] of factsById){
    const item=el('li');
    item.tabIndex=-1;
    targets.set(id,item);
    item.append(el('b','['+id+'] '+e.label));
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
   d.append(ev);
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
   exportPdf.addEventListener('click',()=>printReport(row,d));
   const status=el('small',null,'sub');status.dataset.reviewStatus='';status.setAttribute('role','status');
   review.addEventListener('click',()=>void changeReview(s,row));
   actions.append(review,exportMd,exportPdf,status);d.append(actions);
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
  s.openReports=s.openReports.filter(item=>item.id!==row.id).slice(0,15);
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
   empty.append(el('small',t('投研工作台','Research desk'),'bp-chat-kicker'),el('h1',t('今天想研究什么？','What would you like to research?')),el('p',t('从一个问题出发，用公开数据核对你的判断。', 'Start with a question. Test your view against public evidence.')));
   s.history.append(empty);
  }
  if(s.errorHistory)s.history.append(el('p',t('暂时无法读取本机历史。','Local history is temporarily unavailable.'),'sub'));
  if(records.length){
   const archived=el('div',null,'bp-research-sessions');
   if(!s.tailId)archived.append(el('p',t('此前的研究 · 独立报告','Earlier research · standalone reports'),'bp-chat-response-meta'));
   if(s.hasEarlier)archived.append(el('p',t('当前显示最近 16 轮。','Showing the most recent 16 turns.'),'sub'));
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
   failedMessage.append(el('strong',t('本次未收到回复','No reply received')),el('p',s.failedTurn.message,'sub'));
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
 function contextOptions(s,force=false){
  const p=profileCache?.profiles.find(p=>p.id===s.picker.value),identity=p?.id+'|'+(p?.model_revision||'');
  const limit=Number.isSafeInteger(p?.context_window)&&p.context_window>=1024?p.context_window:null;
  if(force||s.contextIdentity!==identity){
   s.contextIdentity=identity;s.contextPicker.replaceChildren();
   const title=limit?t('上下文 最大 ','Context max ')+tokenText(limit):t('上下文 自动（上限未知）','Context auto (max unknown)');
   s.contextPicker.append(new Option(title,limit?String(limit):''));
   for(const n of [1024,2048,4096,8192,16384,32768,65536,131072,262144,1048576])if(limit===null||n<limit)s.contextPicker.append(new Option((limit?t('上下文 ','Context '):t('输入预算 ','Context budget '))+tokenText(n),String(n)));
  }
  const output=Math.min(s.modePicker.value==='report'?8192:4096,Number.isSafeInteger(p?.max_output_tokens)&&p.max_output_tokens>0?p.max_output_tokens:262144);
  s.contextNote.textContent=p?t('正文输出上限：','Final answer output cap: ')+tokenText(output)+t(' 词元，按输入剩余范围缩减；模型配置的上下文上限：',' tokens, reduced for input; configured model context maximum: ')+tokenText(limit)+t('。工具规划可能另有用量；实际词元由服务商报告。','. Tool planning may use additional tokens; actual counts come from the provider.'):'';
 }
 function controls(s){
  const available=!!s.picker.value, loading=s.profileState==='loading', failed=s.profileState==='failed';
  s.picker.disabled=s.busy||!available;
  s.modePicker.disabled=s.busy;
  s.contextPicker.disabled=s.busy||!available||!persistedId.test(profileCache?.profiles.find(p=>p.id===s.picker.value)?.model_revision??'');s.contextPicker.hidden=!available;
  contextOptions(s);
  s.modelChoice.hidden=!available;
  s.setup.hidden=available||loading||failed;
  s.reload.hidden=!failed;
  s.send.disabled=s.busy||s.historyOpening||!!pendingId||loading||!available||!s.question.value.trim();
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
    s.status.textContent=t('已查到失败结果，没有重新调用模型。','Failure recovered; the model was not called again.');
    if(result.code!=='AI_RESEARCH_TURN_UNCERTAIN'){clearTurn(id);s.pendingQuestion='';s.previewText='';history(s);}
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
   const prior=s.picker.value||s.initialProfile;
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
  const s={symbol,section,history:area,question,picker,reload,setup,modelChoice,modelNotice,send,status,turnActions,profileState:'loading',items:[],openReports:[],loaded:false,busy:false,reviewPending:new Set(),reviewEdits:new Map(),reviewRevision:0};
  const modeLabel=el('label',t('输出模式','Output mode'),'bp-chat-sr'),modePicker=el('select');
  s.modePicker=modePicker;
  modeLabel.htmlFor=modePicker.id='bp-research-mode';
  modePicker.className='bp-research-mode-select';
  modePicker.append(new Option(t('简报','Brief'),'brief'),new Option(t('深度研报 · 单只 A 股','Report · one A-share'),'report'));
  const contextLabel=el('label',t('上下文范围','Context scope'),'bp-chat-sr'),contextPicker=el('select');
  contextPicker.id='bp-research-context';contextPicker.className='bp-research-context-select';contextLabel.htmlFor=contextPicker.id;
  s.contextPicker=contextPicker;s.contextNote=el('p',null,'bp-chat-context-note');
  const modelSlot=el('div',null,'bp-chat-model-slot');modelSlot.append(modelChoice,modeLabel,modePicker,contextLabel,contextPicker,setup,reload);
  const studioLink=el('a',t('深度研报工作台','Research studio'),'bp-chat-utility');
  studioLink.href='/workbench/research-studio.html'+(ticker.test(symbol??'')?'?symbol='+encodeURIComponent(symbol):'');
  modelSlot.append(studioLink);

  const tools=window.MakeResearchTools?.({question});s.tools=tools;
  if(tools?.node){const quick=el('div',null,'bp-chat-quick-tools');quick.append(tools.node);bar.append(quick);bar.classList.add('bp-chat-bar-with-tools');}
  const sendActions=el('div',null,'bp-chat-send-actions');
  s.voice=window.MakeResearchVoice?.({question});
  if(s.voice?.node)sendActions.append(s.voice.node);
  sendActions.append(send);
  bar.append(modelSlot,sendActions);
  const foot=el('div',null,'bp-chat-foot');
  foot.append(el('p',t('向所选模型发送问题、可用公开资料及本对话最近三轮的摘要片段。不发送附件或账户信息。','Sends your question, public evidence and excerpts from up to three recent turns in this chat to the selected model. No attachments or account data.'),'bp-chat-privacy'),modelNotice,s.contextNote,status,turnActions);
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
  section.append(reading,latestSlot,composer);
  recoverButton.addEventListener('click',()=>void recoverTurn(s,pendingId));
  dismissButton.addEventListener('click',()=>{
   if(s.busy||s.recovering||!pendingId)return;
   if(!window.confirm(t('上一次请求可能已计费。不再等待不会取消模型请求，也不会重发。确定清除等待标记？','The previous request may have been billed. Stopping the wait does not cancel or resend it. Clear the pending indicator?')))return;
   clearTurn(pendingId);s.pendingQuestion='';s.previewText='';history(s);s.status.textContent=t('已停止等待，没有发起新请求。','Stopped waiting. No new request was sent.');
  });
  question.addEventListener('input',()=>{status.textContent='';controls(s);});
  picker.addEventListener('change',()=>{contextOptions(s,true);controls(s);});
  modePicker.addEventListener('change',()=>controls(s));contextPicker.addEventListener('change',()=>controls(s));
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
   const value=question.value.trim(),parentId=s.tailId??null,selection=contextPicker.value,revision=profile.model_revision;let turnId=null;
   s.failedTurn=null;
   s.busy=true;question.readOnly=true;
   status.textContent=t('正在查找可用公开资料…','Checking for available public evidence…');controls(s);
   try{
    const result=await request(endpoint+'/intent',{question:value,hint:ticker.test(s.freeReport?.symbol??'')?s.freeReport.symbol:ticker.test(s.symbol)?s.symbol:null}).catch(()=>null);
    if(current!==s||!section.isConnected||question.value.trim()!==value||picker.value!==profile.id||contextPicker.value!==selection||!profileCache?.profiles.some(p=>p.id===profile.id&&p.model_revision===revision&&ready(p))){
     status.textContent=t('未发送；研究范围或模型已变更。','Not sent. The research scope or model changed.');return;
    }
    let symbol=result?.status==='education'?'EDUCATION':'GENERAL',symbols=[];
    if(result?.status==='resolved'){
     try{symbols=subjects(result,result.symbol);symbol=result.symbol;}catch{/* optional evidence match is not a send requirement */}
    }
    const reportMode=modePicker.value==='report'?'report':'brief';
    if(reportMode==='report'&&(symbols.length!==1||symbol==='BTC-USDT')){
     status.textContent=t('深度研报仅支持单只 A 股，请明确标的或切换为简报。本次未发送。','Reports require one A-share. Specify one or choose Brief. Nothing sent.');return;
    }
    turnId=globalThis.crypto?.randomUUID?.().replaceAll('-','');
    if(!persistedId.test(turnId??'')||readPending()||!rememberTurn(turnId)){
     status.textContent=t('无法安全记录本次请求，尚未发送。','Could not safely track this request. Nothing was sent.');return;
    }
    s.pendingQuestion=value;s.previewText='';s.previewStage='evidence';s.jumpLatest=true;
    status.textContent=symbol==='GENERAL'?t('开放研究 · 交给模型分析','Open research · analyzing with model'):
     symbol==='EDUCATION'?t('投教问题 · 不发送标的证据','Investor education · no instrument evidence'):
     (reportMode==='report'?t('深度研报 · 最多五项取证与测算：','Full report · up to five lookups: '):t('研究范围：','Scope: '))+symbols.join(' / ');
    history(s);
    const r=await streamResearch({symbol,symbols,question:value,profile_id:profile.id,turn_id:turnId,mode:reportMode,...(persistedId.test(revision??'')?{context_limit:selection?Number(selection):null,model_revision:revision}:{}),...(parentId?{parent_id:parentId}:{})},packet=>{
     if(packet.type==='status'&&['evidence','generating'].includes(packet.stage))s.previewStage=packet.stage;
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
    status.textContent=row.incomplete===true?t('已保存收到的部分，没有自动继续生成。','Saved the partial reply without automatically continuing.'):t('本次研究已保存，不构成投资建议。','This research was saved. It is not investment advice.');
   }catch(err){
    if(turnId&&pendingId===turnId&&['AI_RESEARCH_INVALID','AI_RESEARCH_BUSY','AI_RESEARCH_STORAGE_FULL','AI_RESEARCH_NOT_FOUND','CROSS_ORIGIN','INVALID_BODY'].includes(err?.code)){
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
 return {action(which,trigger){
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
  if(pendingId&&!s.busy&&!s.recoveryChecked){
   s.recoveryChecked=true;void recoverTurn(s,pendingId);
  }
  if(historySelection?.symbol===s.symbol){s.selectedReport=historySelection.row;history(s);}
 }};
};
