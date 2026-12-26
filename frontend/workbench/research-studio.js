'use strict';

(() => {
  const endpoint = '/api/v1/research-studio';
  const modelEndpoint = '/api/v1/models/settings';
  const modelId = /^[a-f0-9]{32}$/;
  const display = (() => {
    const key='beyondprice.local-workspace.v1.display';
    try {
      const local=JSON.parse(sessionStorage.getItem(key)||localStorage.getItem(key)||'null');
      if(local&&local.value&&['zh-CN','en-US'].includes(local.value.language))return local.value;
      const legacy=JSON.parse(localStorage.getItem('beyondprice.display.v1')||'null');
      if(legacy&&['zh-CN','en-US'].includes(legacy.language))return legacy;
    }catch{}
    return {language:'zh-CN',zone:'Asia/Shanghai'};
  })();
  const language=display.language==='en-US'?'en-US':'zh-CN';
  const en={
    '价格之外':'BeyondPrice','深度研报':'Research studio','返回工作台':'Back to workbench','返回工作台 ↗':'Back to workbench ↗','深度研报工作台':'Deep research studio',
    '从财务与披露证据出发，拆解业务驱动、重算三档情景，交付可复核的研报。':'Build reviewable research from financial and filing evidence, business drivers and three explicit scenarios.',
    '导出 Markdown':'Export Markdown','打印研报':'Print report','研究对象':'Research subject','行业模型':'Industry model','证券代码':'Ticker',
    'A 股与美股使用本机已配置的数据源。读取由下方按钮触发。':'A-share and US data use configured local sources. Fetch only on request.',
    '读取公司资料':'Fetch company data','载入纯合成示例':'Load synthetic example','手工录入财务':'Enter financials manually','导入本地资料':'Import local data','工作台模型输入 JSON':'Model input JSON',
    '导入并计算':'Import and calculate','SEC Companyfacts 原始 JSON':'SEC Companyfacts JSON','填写美股证券代码，再选择已保存的原始文件。':'Enter a US ticker and choose a locally saved source file.',
    '读取本地 SEC 文件':'Read local SEC file','本地研报历史':'Local report history','刷新':'Refresh','已保存研报':'Saved reports','选择已保存的研报':'Select a saved report','打开研报':'Open report',
    '等待读取本地记录。':'Waiting for local history.','正在读取本地研报历史…':'Reading local report history…','份本地记录':'local records','尚无本地已保存研报。':'No saved local reports.',
    '本地研报历史暂不可读，请手动刷新。':'Local history is temporarily unavailable; refresh manually.',
    '模型输入':'Model input','公司与估值基准':'Company and valuation basis','历史财务与证据':'Financial history and evidence','三档情景假设':'Three scenarios','可比公司输入（可选）':'Comparable company input (optional)',
    '重新计算研报':'Recalculate report','等待资料':'Awaiting data','取消':'Cancel','下方仍为上次计算结果。应用最新输入后，可重新导出或打印。':'The previous result is shown. Recalculate the edited input before exporting or printing.',
    '从一家公司开始':'Start with a company','读取公司资料、手工录入，或用纯合成示例体验行业模型。公开披露、人工录入与情景假设会标注各自来源。':'Read company data, enter financials, or explore a synthetic example. Filings, manual inputs and assumptions retain separate provenance.',
    '正文':'Research','业务驱动、财务表现与反证条件':'Business drivers, financial performance and counter-evidence','估值':'Valuation','悲观、基准与乐观情景及敏感性':'Bear, base and bull scenarios and sensitivities',
    '复核':'Review','原文索引、时点、缺项与审核结果':'Original sources, dates, gaps and review results','研报正文':'Research report','预测与估值':'Forecast & valuation','证据目录':'Evidence','审核':'Review','AI 撰写':'AI draft','AI 草稿':'AI draft',
    '读取宏观观察':'Fetch macro observations','审核结果':'Review results','审核自备研报':'Review local report','粘贴需核对的正文':'Paste report text','核查本地正文':'Review local text','已核查原文':'Reviewed text',
    '研究用途。情景结果随证据与假设变动。':'Research only. Scenario results change with evidence and assumptions.','确认 AI 撰写':'Confirm AI drafting',
    '将向所选模型发送本报告的标的、财务数字和假设。账户资料及附件不会发送。服务商可能计费。':'The selected model will receive this report’s ticker, financials and assumptions. Account data and attachments are excluded. The provider may charge a fee.',
    '撰写模型':'Drafting model','管理模型配置':'Model configuration','确认发送':'Confirm send','上一次 AI 请求的结果尚未确认。先查本地记录，避免重复费用。':'The previous AI result is unresolved. Check the local record to avoid duplicate charges.',
    '查询已保存结果':'Check saved result','清除待确认标记':'Clear unresolved marker',
    '制造与电池':'Manufacturing & batteries','消费':'Consumer','银行':'Banking','半导体':'Semiconductors','订阅软件':'Subscription software','资源与能源':'Resources & energy','悲观':'Bear','基准':'Base','乐观':'Bull',
    '通过':'Pass','可计算':'Computable','完整':'Complete','已计算':'Calculated','已复核':'Reviewed','可复核草稿':'Reviewable draft','未通过':'Failed','退回':'Rejected','暂不可用':'Unavailable','缺少资料':'Missing data','资料不完整':'Incomplete','部分可用':'Partial','待审核草稿':'Draft','待核对':'Review required','未计算':'Not calculated','暂不适用':'Not applicable','不适用':'Not applicable','资料不足':'Insufficient data','有局限':'Limited','超出区间':'Out of range','仅情景假设':'Scenario only','待核实':'Unverified','待复核':'Needs review',
    '财年':'Fiscal year','财年截止':'Period end','披露日期':'Disclosure date','营业收入':'Revenue','营业利润':'Operating profit','净利润':'Net income','毛利':'Gross profit','经营现金流':'Operating cash flow','资本开支':'Capex','权益':'Equity','有息债务':'Interest-bearing debt','现金':'Cash','股数':'Shares','营运资本':'Working capital','折旧及摊销':'D&A','少数股东权益':'Minority interest','非经营资产':'Non-operating assets','优先股权益':'Preferred equity','每股收益':'EPS','企业自由现金流':'FCFF','出货量':'Shipments','实现单价':'Realized price','渠道销量':'Channel volume','直营单价':'Direct price','批发单价':'Wholesale price','直营占比':'Direct mix','生息资产':'Earning assets','风险加权资产':'RWA','核心一级资本':'CET1','平均售价':'ASP','年度经常性收入':'ARR','可售产量':'Saleable production','实现价格':'Realized price','可采储量':'Recoverable reserves','周期调整后净利润':'Normalized net income','毛利率':'Gross margin','营业利润率':'Operating margin','净利率':'Net margin','经营现金流率':'OCF margin','资本开支比率':'Capex ratio','应计比率':'Accrual ratio','净债务':'Net debt','净资产收益率':'ROE','核心一级资本比率':'CET1 ratio','加权资本成本':'WACC','权益成本':'Cost of equity','永续增长率':'Terminal growth','企业价值':'EV','权益价值':'Equity value','债务调整':'Debt adjustment','现金调整':'Cash adjustment','市值':'Market capitalization','隐含增长率':'Implied growth','隐含利润率':'Implied margin','隐含净资产收益率':'Implied ROE','终值':'Terminal value','折现后终值':'PV of terminal value','显式期现值':'PV of explicit period','终值占比':'Terminal share','折现率':'Discount rate',
    '预计期末普通股股数':'Projected ending common shares','总资产':'Total assets','总负债':'Total liabilities','总权益':'Total equity','期初现金':'Opening cash','期末现金':'Closing cash','投资现金流':'Investing cash flow','筹资现金流':'Financing cash flow','汇兑变动':'FX cash effect',
    '企业自由现金流折现':'FCFF DCF','现金流折现':'DCF','剩余收益法':'Residual income','股利折现':'Dividend discount','合理市净率':'Justified P/B','市盈率':'P/E','市净率':'P/B','企业价值／营业利润':'EV/EBIT','企业价值／收入':'EV/revenue',
    '币种':'Currency','资料截止日期':'Information cutoff date','价格日期':'Price date','参考价格（每股）':'Reference price (per share)','人工补录依据':'Manual input provenance','移除此年':'Remove year','新增财年':'Add fiscal year','编辑情景':'Edit scenario',
    '先计算一次财务草稿，工作台将载入所选行业的情景参数。':'Calculate the initial draft to load this industry’s scenario parameters.','三档分别录入。百分比用小数，例如 0.05 表示 5%。':'Enter each scenario separately. Use decimals, e.g. 0.05 means 5%.',
    '金额填原币元，股数填股。留空保留缺项。若填写资料截止日期，每个历史财年均需提供披露日期。':'Money in native currency units, shares in shares. Leave missing values blank. If using a cutoff date, each year needs its disclosure date.',
    '悲观情景':'Bear scenario','基准情景':'Base scenario','乐观情景':'Bull scenario','待填写':'Not entered','未指定财年':'Unspecified year','原币元':'Native currency units','倍数':'Multiple','小数':'Decimal','原币元／单位':'Currency per unit',
    '录入财务与来源后，可计算研究草稿。':'Enter financials and provenance to calculate a draft.','历史财务与行业驱动':'Financial history and industry drivers','年度财务（金额为原币元，股数为股）':'Annual financials (native currency; shares)','行业驱动（采用原始披露单位）':'Industry drivers (reported units)','披露时点与证据编号':'Disclosure dates and evidence IDs','证据编号':'Evidence IDs',
    '绝对估值':'Absolute valuation','三档情景 · 金额为原币元':'Three scenarios · native currency units','情景':'Scenario','方法 / 状态':'Method / status','每股价值':'Value per share','基准情景价值桥':'Base case value bridge','价值桥 · 金额为原币元':'Value bridge · native currency units','项目':'Item','金额':'Amount','双变量敏感性':'Two-variable sensitivity','每股价值敏感性':'Per-share sensitivity',
    '显式期财务预测':'Explicit-period forecast','年度预测 · 金额为原币元':'Annual forecast · native currency units','自由现金流':'Free cash flow','相对估值':'Relative valuation','同行倍数区间':'Peer multiples','统计量':'Statistic','同行估值 · 每股价值':'Peer valuation · value per share','分位':'Quantile','反向估值':'Reverse valuation','市价隐含条件':'Market-implied assumptions','指标':'Metric','结果':'Result',
    '财务勾稽与异常检查':'Financial reconciliation and exceptions','历史财务质量指标':'Historical financial quality','公式勾稽 · 差额为原币元':'Reconciliation · residual in native currency','检查':'Check','状态':'Status','差额':'Residual','缺项':'Missing fields','系统正文核查':'System report review','AI 草稿核查':'AI draft review','本地自备正文核查':'Local text review','正文检查':'Text review','检查项':'Check','说明':'Description',
    '披露与原文索引':'Filings and original sources','查看来源':'Open source','打开披露':'Open filing','宏观观察':'Macro observations','宏观观察单独列示，未写入公司财务模型。':'Macro observations are separate and are not inserted into company financial models.',
    '来源':'Source','资料截止':'Information cutoff','参考价格':'Reference price','模型版本':'Model version','保存时间':'Saved at','本地草稿编号':'Local draft ID','公司深度研究':'Company research','纯合成示例':'Synthetic example','纯合成示例 · 非真实数据':'Synthetic example · not real data','纯合成数据':'Synthetic data','来源待核验':'Provenance unverified',
    '处理中':'Working','已完成':'Complete','未完成':'Incomplete','已取消等待':'Stopped waiting','结果待确认。':'Outcome unconfirmed.','输入已修改，需重新计算。':'Inputs changed. Recalculate before using results.','当前输入与上次计算一致。':'Inputs match the last calculation.','纯合成示例不发送给真实模型。':'Synthetic examples are not sent to real models.',
    '正在读取用户指定公司的公开资料...':'Reading selected company public data…','公司资料与研报草稿已保存。':'Company data and draft saved.','正在载入纯合成示例...':'Loading synthetic example…','纯合成示例已载入，不代表真实公司数据。':'Synthetic example loaded, not real company data.','正在重算三档情景与审计...':'Recalculating scenarios and audit…','研报草稿已保存并重新计算。':'Draft saved and recalculated.','正在读取已保存研报...':'Reading saved report…','已读取本地研报。':'Local report loaded.',
    '正在读取已配置模型…':'Reading configured models…','请选择模型。仅在确认发送后调用。':'Choose a model. It is called only after confirmation.','没有可用模型。请先在模型设置中配置。':'No available model. Configure one in settings.','暂时无法读取本机模型配置。':'Local model profiles are unavailable.','正在生成 AI 研报草稿...':'Generating AI draft…','AI 草稿已返回；需人工复核。':'AI draft returned; human review required.',
    '可比公司':'Comparable company','新增可比公司':'Add comparable company','移除此公司':'Remove company','财务口径':'Financial basis','市值（原币元）':'Market cap (native currency)','企业价值（原币元）':'Enterprise value (native currency)','财务分母（原币元）':'Financial denominator (native currency)'
  };
  const ui=text=>language==='en-US'&&typeof text==='string'?(en[text]||text):text;
  function localizeStatic(){
    document.documentElement.lang=language;
    if(language!=='en-US')return;
    const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    let node;while((node=walker.nextNode())){
      const value=node.textContent,trimmed=value.trim(),translated=ui(trimmed);
      if(trimmed&&translated!==trimmed)node.textContent=value.replace(trimmed,translated);
    }
    for(const el of document.querySelectorAll('[aria-label],[placeholder]')){
      for(const attr of ['aria-label','placeholder'])if(el.hasAttribute(attr)){const before=el.getAttribute(attr);el.setAttribute(attr,ui(before));}
    }
    document.title='Research studio · BeyondPrice';
  }
  const industryLabels = {
    manufacturing: '制造与电池',
    consumer: '消费',
    bank: '银行',
    semiconductor: '半导体',
    software: '订阅软件',
    resources: '资源与能源',
  };
  const scenarioLabels = {bear: '悲观', base: '基准', bull: '乐观'};
  const statusLabels = {
    review: '待核对', pass: '通过', passed: '通过', ok: '可计算', complete: '完整', available: '可计算',
    ready: '可计算', calculated: '已计算', verified: '已复核', reviewable: '可复核草稿',
    fail: '未通过', failed: '未通过', rejected: '退回', blocked: '暂不可用',
    missing: '缺少资料', incomplete: '资料不完整', partial: '部分可用', draft: '待审核草稿',
    caution: '待核对', warning: '待核对', warn: '待核对', skipped: '未计算',
    unsupported: '暂不适用', not_applicable: '不适用', unavailable: '暂不可用',
    insufficient: '资料不足', insufficient_data: '资料不足', limited: '有局限',
    out_of_range: '超出区间', assumptions_only: '仅情景假设', unverified: '待核实',
  };
  const fieldLabels = {
    year: '财年', period_end: '财年截止', disclosed_date: '披露日期',
    revenue: '营业收入', op_profit: '营业利润', net_income: '净利润',
    gross_profit: '毛利', ocf: '经营现金流', capex: '资本开支', equity: '权益',
    debt: '有息债务', cash: '现金', shares: '股数', nwc: '营运资本',
    da: '折旧及摊销', minority_interest: '少数股东权益', non_operating_assets: '非经营资产',
    preferred_equity: '优先股权益', eps: '每股收益', fcff: '企业自由现金流',
    output_volume: '出货量', selling_price: '实现单价',
    channel_volume: '渠道销量', direct_price: '直营单价', wholesale_price: '批发单价',
    direct_mix: '直营占比', earning_assets: '生息资产', risk_weighted_assets: '风险加权资产',
    cet1_capital: '核心一级资本', shipments: '出货量', asp: '平均售价', arr: '年度经常性收入',
    production: '可售产量', realized_price: '实现价格', reserves: '可采储量',
    normalized_net_income: '周期调整后净利润', gross_margin: '毛利率', op_margin: '营业利润率',
    net_margin: '净利率', ocf_margin: '经营现金流率', capex_ratio: '资本开支比率',
    accrual_ratio: '应计比率', net_debt: '净债务', roe: '净资产收益率',
    cet1_ratio: '核心一级资本比率', wacc: '加权资本成本', cost_of_equity: '权益成本',
    terminal_growth: '永续增长率', enterprise_value: '企业价值', equity_value: '权益价值',
    debt_adjustment: '债务调整', cash_adjustment: '现金调整', market_cap: '市值',
    implied_growth: '隐含增长率', implied_margin: '隐含利润率', implied_roe: '隐含净资产收益率',
    terminal_value: '终值', pv_terminal: '折现后终值', pv_explicit: '显式期现值',
    terminal_share: '终值占比', discount_rate: '折现率', assets:'总资产', liabilities:'总负债', total_equity:'总权益', opening_cash:'期初现金', closing_cash:'期末现金', cash_from_investing:'投资现金流', cash_from_financing:'筹资现金流', cash_fx:'汇兑变动', revenue_yoy:'收入同比', cash_conversion:'现金转化倍数', cash_after_capex:'资本开支后现金差额', eps_on_provided_shares:'按输入股份计算的EPS', required_terminal_roic:'隐含终值ROIC', required_terminal_roe:'隐含终值ROE', terminal_roe:'终值ROE', terminal_roic:'终值ROIC', steady_fcff_factor:'延续现金流倍数', q1:'Q1', median:'中位数', q3:'Q3',
  };
  const historicalFields = [
    'revenue', 'op_profit', 'net_income', 'gross_profit', 'ocf', 'capex', 'equity',
    'debt', 'cash', 'shares', 'nwc', 'da', 'minority_interest', 'non_operating_assets', 'preferred_equity', 'assets','liabilities','total_equity','opening_cash','closing_cash','cash_from_investing','cash_from_financing','cash_fx',
  ];
  const driverFields = {
    manufacturing: ['output_volume', 'selling_price'],
    consumer: ['channel_volume', 'direct_price', 'wholesale_price', 'direct_mix'],
    bank: ['earning_assets', 'risk_weighted_assets', 'cet1_capital'],
    semiconductor: ['shipments', 'asp'],
    software: ['arr'],
    resources: ['production', 'realized_price', 'reserves', 'normalized_net_income'],
  };
  const methods = {
    fcff: '企业自由现金流折现', fcff_dcf: '企业自由现金流折现', dcf: '现金流折现',
    residual_income: '剩余收益法', dividend_discount: '股利折现',
    justified_pb: '合理市净率', pe: '市盈率', pb: '市净率',
    ev_ebit: '企业价值／营业利润', ev_sales: '企业价值／收入', ev_revenue: '企业价值／收入',
    implied_roe: '隐含净资产收益率', reserve_dcf:'储量期现金流折现', PE:'市盈率', PB:'市净率', PE_NORMALIZED:'周期调整后市盈率', EV_REVENUE:'企业价值／收入', implied_terminal_roe:'隐含终值ROE', implied_terminal_roic:'隐含终值ROIC', implied_steady_fcff:'隐含延续现金流',
  };
  const state = {
    request: null, historyRequest: null, inputEpoch: 0, stale: false, draftId: null, pack: null, tab:'brief',
    result: null,
    draft: null,
    dirty: false,
    source: '',
    schema: [],
    scenario: 'base',
    profiles: [],
    aiDraft: null,
    review: null,
    macro: null,
  };
  const $ = (id) => document.getElementById(id);
  const rows = (data) => Array.isArray(data) ? data : [];
  const entry = (data) => data && typeof data === 'object' && !Array.isArray(data) ? data : {};
  const present = (value) => value !== null && value !== undefined && value !== '';
  const literal = (value) => typeof value === 'string' || typeof value === 'number' ? String(value) : '';
  const describe = (value) => literal(value) || '—';
  const known = (map, key) => Object.hasOwn(map, key) ? ui(map[key]) : literal(key);
  const own = (obj, key) => Object.hasOwn(obj, key) ? obj[key] : undefined;
  const dateToday=()=>{try{return new Intl.DateTimeFormat('sv-SE',{year:'numeric',month:'2-digit',day:'2-digit',timeZone:display.zone==='local'?undefined:display.zone}).format(new Date());}catch{return new Date().toLocaleDateString('sv-SE');}};
  const studioTimeFormatter=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
  function studioTime(value){
    const raw=literal(value);
    // A disclosure/observation date is source data, not an instant.
    if(!/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(raw))return raw;
    const instant=new Date(raw);
    return Number.isFinite(instant.getTime())?studioTimeFormatter.format(instant)+' UTC+8':raw;
  }
  function sourceReviewLabel(value){
    return value==='linked'?(language==='en-US'?'Source linked':'来源已关联'):
      value==='partial'?(language==='en-US'?'Partial evidence':'证据部分可用'):literal(value);
  }
  const numeric=new Intl.NumberFormat(language,{maximumFractionDigits:2});
  const percentage=new Intl.NumberFormat(language,{style:'percent',maximumFractionDigits:2});
  function fieldName(value){const raw=literal(value),key=raw.split('.').at(-1);return Object.hasOwn(fieldLabels,key)?known(fieldLabels,key):literal(state.schema.find(spec=>spec.key===key)?.label)||raw;}
  const decimal = /^-?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i;

  function number(value, format = numeric) {
    const text = literal(value);
    if (!decimal.test(text)||!Number.isFinite(Number(text))) return '—';
    const rendered = format.format(text);
    if (rendered === '-0' || rendered === '0' || rendered === '-0%' || rendered === '0%') {
      if(Number(text)<0)return format===percentage?'(-0.01%, 0)':'(-0.01, 0)';
      if(Number(text)>0)return format===percentage?'(0, 0.01%)':'(0, 0.01)';
      return format.format(0);
    }
    return rendered;
  }

  function element(tag, value, className) {
    const node = document.createElement(tag);
    if (value !== undefined) node.textContent = ui(String(value));
    if (className) node.className = className;
    return node;
  }

  function option(value, label) {
    const node = element('option', label);
    node.value = value;
    return node;
  }

  function button(label, handler) {
    const node = element('button', label, 'button compact');
    node.type = 'button';
    node.addEventListener('click', handler);
    return node;
  }

  function listNote(parent, text) {
    parent.append(element('p', text, 'body-note'));
  }

  function safeUrl(value) {
    try {
      const url = new URL(literal(value));
      if (url.protocol === 'https:' && !url.username && !url.password) return url.href;
    } catch {
      return '';
    }
    return '';
  }

  function sourceLink(value, label = '查看来源') {
    const url = safeUrl(value);
    if (!url) return null;
    const node = element('a', label, 'source-link');
    node.href = url;
    node.target = '_blank';
    node.rel = 'noopener noreferrer';
    return node;
  }

  function statusLabel(status) {
    return known(statusLabels, status) || '待复核';
  }

  function statusTone(status) {
    if (['pass', 'passed', 'available', 'calculated', 'ok', 'ready', 'verified', 'complete'].includes(status)) return 'pass';
    if (['fail', 'failed', 'rejected', 'blocked'].includes(status)) return 'fail';
    if (['warning', 'warn', 'caution', 'draft', 'missing', 'incomplete', 'partial', 'limited', 'insufficient', 'insufficient_data', 'reviewable', 'unverified'].includes(status)) return 'caution';
    return 'neutral';
  }

  function showPill(node, status, label = statusLabel(status)) {
    node.textContent = label;
    node.dataset.tone = statusTone(status);
  }

  function displayDetails(values) {
    const details = values.filter(([, value]) => present(value));
    return details.map(([label, value]) => label ? label + ' ' + value : value).join(' · ');
  }

  function numericField(label, value, onChange, options = {}) {
    return editorField(label, value, onChange, {type: 'number', step: 'any', ...options});
  }

  function editorField(label, value, onChange, options = {}) {
    const wrapper = element('label', undefined, 'field');
    const input = element('input');
    input.type = options.type || 'text';
    input.value = literal(value);
    for (const attr of ['step', 'min', 'max', 'maxLength', 'placeholder']) {
      if (present(options[attr])) input[attr] = options[attr];
    }
    input.addEventListener('input', () => {
      onChange(input.value);
      markDirty();
    });
    wrapper.append(element('span', label), input);
    return wrapper;
  }

  function setOptional(target, key, value) {
    if (value === '') delete target[key];
    else target[key] = value;
  }

  function markDirty() {
    if (!state.dirty) {
      state.dirty = true;
      syncControls();
    }
  }

  function renderProfile(draft) {
    const parent = $('profile-inputs');
    const identity = element('div', undefined, 'compact-fields');
    identity.append(
      editorField('证券代码', draft.symbol, (value) => { draft.symbol = value.trim().toUpperCase(); }, {maxLength: 32}),
      editorField('币种', draft.currency, (value) => { draft.currency = value.trim().toUpperCase(); }, {maxLength: 3, placeholder: 'CNY'}),
    );
    if(state.draftId)identity.querySelectorAll('input').forEach(n=>{n.readOnly=true;n.dataset.locked='true';n.disabled=true;});
    const dates = element('div', undefined, 'compact-fields');
    dates.append(
      editorField('资料截止日期', draft.as_of, (value) => setOptional(draft, 'as_of', value), {type: 'date'}),
      editorField('价格日期', draft.price_date, (value) => setOptional(draft, 'price_date', value), {type: 'date'}),
      numericField('参考价格（每股）', draft.price, (value) => setOptional(draft, 'price', value), {min: '0'}),
    );
    parent.replaceChildren(identity, dates);
  }

  function appendHistory(draft) {
    const used = new Set(draft.history.map((row) => Number(row.year)));
    const current = Number(dateToday().slice(0, 4));
    let year = current - 1;
    while (used.has(year)) year -= 1;
    draft.history.unshift({year});
    renderHistory(draft, 0);
    markDirty();
  }

  function renderHistory(draft, openIndex = -1) {
    const container = $('history-inputs');
    const fields = [...new Set([...historicalFields, ...rows(driverFields[draft.industry])])];
    container.replaceChildren(
      element('p', '金额填原币元，股数填股。留空保留缺项。若填写资料截止日期，每个历史财年均需提供披露日期。', 'form-note'),
      editorField('人工补录依据', draft.manual_source, (value) => setOptional(draft, 'manual_source', value.trim()), {maxLength: 140, placeholder: '例如公司年报第 32 页'}),
    );
    draft.history.forEach((record, index) => {
      const section = element('details', undefined, 'history-year');
      const summary = element('summary', present(record.year) ? record.year + ' 财年' : '未指定财年');
      section.open = openIndex === index;
      const body = element('div', undefined, 'detail-body');
      const grid = element('div', undefined, 'compact-fields');
      grid.append(
        numericField('财年', record.year, (value) => {
          if(value==='')delete record.year;else record.year=Number(value);record.evidence_ids=[];
          summary.textContent = value ? value + ' 财年' : '未指定财年';
        }, {min: '1900', max: '2200', step: '1'}),
        editorField('财年截止', record.period_end, (value) => {setOptional(record, 'period_end', value);record.evidence_ids=[];}, {type: 'date'}),
        editorField('披露日期', record.disclosed_date, (value) => {setOptional(record, 'disclosed_date', value);record.evidence_ids=[];}, {type: 'date'}),
      );
      for (const key of fields) {
        grid.append(numericField(fieldLabels[key], record[key], (value) => {setOptional(record, key, value);record.evidence_ids=[];}));
      }
      body.append(grid, button('移除此年', () => {
        draft.history.splice(index, 1);
        renderHistory(draft);
        markDirty();
      }));
      section.append(summary, body);
      container.append(section);
    });
    const add = button('新增财年', () => appendHistory(draft));
    add.disabled = draft.history.length >= 12;if(add.disabled)add.dataset.locked='true';
    container.append(add);
  }

  function assumptionUnit(spec) {
    if (spec.unit === 'ratio') return spec.key === 'beta' ? '倍数' : '小数';
    if (spec.unit === 'currency') return '原币元';
    if (spec.unit === 'currency_per_unit') return '原币元／单位';
    return literal(spec.unit);
  }

  function renderAssumptions(draft) {
    const parent = $('assumption-inputs');
    parent.replaceChildren();
    if (!state.schema.length) {
      listNote(parent, '先计算一次财务草稿，工作台将载入所选行业的情景参数。');
      return;
    }
    const picker = element('label', undefined, 'field');
    const select = element('select');
    for (const [key, label] of Object.entries(scenarioLabels)) select.append(option(key, label + '情景'));
    select.value = state.scenario;
    select.addEventListener('change', () => {
      state.scenario = select.value;
      renderAssumptions(draft);
    });
    picker.append(element('span', '编辑情景'), select);
    const pickerRow = element('div', undefined, 'scenario-picker');
    pickerRow.append(picker);
    parent.append(pickerRow);
    parent.append(element('p', '三档分别录入。百分比用小数，例如 0.05 表示 5%。', 'form-note'));
    const grid = element('div', undefined, 'compact-fields');
    for (const spec of state.schema) {
      if (!/^[a-z][a-z_0-9]*$/.test(literal(spec.key))) continue;
      const unit = assumptionUnit(spec);
      const label = language==='en-US'?(Object.hasOwn(fieldLabels,spec.key)?known(fieldLabels,spec.key):spec.key.replaceAll('_',' ')):(literal(spec.label)||spec.key);
      const target = draft.assumptions[state.scenario];
      const sample = entry(spec.examples)[state.scenario];
      grid.append(numericField(label + (unit ? '（' + unit + '）' : ''), own(target, spec.key), (value) => {
        setOptional(target, spec.key, value);
      }, {
        min: literal(spec.min),
        max: literal(spec.max),
        placeholder: present(sample) ? '示例 ' + sample : '待填写',
      }));
    }
    parent.append(grid);
  }

  function renderPeers(draft) {
    const parent=$('peer-inputs');
    draft.peers=rows(draft.peers).map(entry);
    const metric = {bank:['market_cap','equity','reported'],resources:['market_cap','normalized_net_income','normalized'],software:['enterprise_value','revenue','reported']}[draft.industry]||['market_cap','net_income','reported'];
    parent.replaceChildren(element('p','可比公司需与标的行业、币种、财年、估值日期和财务口径一致。输入真实已披露数据；至少三家合格可比公司才计算区间。','form-note'));
    draft.peers.forEach((peer,index)=>{
      const detail=element('details',undefined,'history-year'),summary=element('summary',literal(peer.symbol)||ui('可比公司')+' '+String(index+1));
      const body=element('div',undefined,'detail-body'),grid=element('div',undefined,'compact-fields');
      grid.append(editorField('证券代码',peer.symbol,(x)=>{peer.symbol=x.trim().toUpperCase();summary.textContent=peer.symbol||ui('可比公司');},{maxLength:32}));
      grid.append(numericField('财年',peer.year,x=>setOptional(peer,'year',x===''?'':Number(x)),{min:'1900',max:'2200',step:'1'}));
      grid.append(editorField('价格日期',peer.price_date,x=>setOptional(peer,'price_date',x),{type:'date'}));
      grid.append(editorField('披露日期',peer.disclosed_date,x=>setOptional(peer,'disclosed_date',x),{type:'date'}));
      grid.append(numericField(known(fieldLabels,metric[0]),peer[metric[0]],x=>setOptional(peer,metric[0],x)));
      grid.append(numericField(known(fieldLabels,metric[1]),peer[metric[1]],x=>setOptional(peer,metric[1],x)));
      body.append(grid,element('p',displayDetails([['行业',known(industryLabels,peer.industry)],['币种',literal(peer.currency)],['财务口径',literal(peer.basis)]]),'form-note'));
      body.append(button('移除此公司',()=>{draft.peers.splice(index,1);renderPeers(draft);markDirty();}));
      detail.append(summary,body);parent.append(detail);
    });
    const add=button('新增可比公司',()=>{
      const year=rows(draft.history).map(r=>Number(r.year)).filter(Number.isFinite).sort((a,b)=>b-a)[0];
      draft.peers.push({symbol:'',industry:draft.industry,currency:draft.currency,year:year||Number(dateToday().slice(0,4))-1,basis:metric[2],synthetic:draft.synthetic===true,...(draft.price_date?{price_date:draft.price_date}:{})});
      renderPeers(draft);markDirty();parent.querySelector('details:last-of-type').open=true;
    });
    if(draft.peers.length>=40){add.disabled=true;add.dataset.locked='true';}
    parent.append(add);
  }

  function renderEditor(historyOpen = false) {
    const draft = state.draft;
    $('editor').hidden = !draft;
    if (!draft) return;
    const market = known(industryLabels, draft.industry);
    $('editor-unit').textContent = [draft.symbol, market, draft.currency].filter(Boolean).join(' · ');
    renderProfile(draft);
    renderHistory(draft, historyOpen ? 0 : -1);
    renderAssumptions(draft);
    renderPeers(draft);
    $('profile-details').open = historyOpen;
    $('history-details').open = historyOpen;
  }

  function normalizeDraft(payload) {
    const draft = structuredClone(payload);
    draft.history = rows(draft.history).map(entry);
    draft.peers=rows(draft.peers).map(entry);
    draft.assumptions = entry(draft.assumptions);
    for (const scenario of Object.keys(scenarioLabels)) draft.assumptions[scenario] = entry(draft.assumptions[scenario]);
    return draft;
  }

  function manualCompany() {
    const symbol = $('symbol').value.trim().toUpperCase();
    const us = /^[A-Z][A-Z0-9.-]{0,9}$/.test(symbol);
    const draft = {
      symbol,
      industry: $('industry').value,
      currency: us ? 'USD' : 'CNY',
      history: [{year: Number(dateToday().slice(0, 4)) - 1}],
      assumptions: {},
    };
    state.source = 'manual';state.draftId=null;state.stale=!!state.pack;
    state.draft = normalizeDraft(draft);
    state.schema = [];
    state.scenario = 'base';
    state.dirty = true;
    renderEditor(true);
    syncControls();
    setStatus('录入财务与来源后，可计算研究草稿。');
    $('editor').querySelector('input')?.focus();
  }

  function table(parent, title, headers, body, config = {}) {
    if (!body.length) return;
    const region = element('div', undefined, 'table-frame');
    region.tabIndex = 0;
    region.setAttribute('role', 'region');
    region.setAttribute('aria-label', title);
    const node = element('table', undefined, config.compact ? 'fit-table' : undefined);
    const head = element('thead');
    const header = element('tr');
    headers.forEach((label, index) => {
      const cell = element('th', label, config.numeric?.includes(index) ? 'num' : undefined);
      cell.scope = 'col';
      header.append(cell);
    });
    head.append(header);
    const tbody = element('tbody');
    body.forEach((data, rowIndex) => {
      const line = element('tr', undefined, rowIndex === config.focus ? 'focus-row' : undefined);
      data.forEach((value, index) => {
        const cell = element(index === 0 ? 'th' : 'td', undefined, config.numeric?.includes(index) ? 'num' : undefined);
        if (index === 0) cell.scope = 'row';
        if (value instanceof Node) cell.append(value);
        else cell.textContent = ui(describe(value));
        line.append(cell);
      });
      tbody.append(line);
    });
    node.append(element('caption', title), head, tbody);
    region.append(node);
    parent.append(region);
  }

  function makeEvidenceId(value) {
    return 'evidence-' + encodeURIComponent(literal(value));
  }

  function appendInline(node, text) {
    const tokens = /(\*\*[^*\n]+\*\*|\x60[^\x60\n]+\x60|\[(?:[A-Za-z]+[-_]?\d+)\]|〔(?:[A-Za-z]+[-_]?\d+)〕)/g;
    let start = 0;
    for (const match of text.matchAll(tokens)) {
      const token = match[0];
      node.append(document.createTextNode(text.slice(start, match.index)));
      if (token.startsWith('**')) node.append(element('strong', token.slice(2, -2)));
      else if (token.startsWith('\x60')) node.append(element('code', token.slice(1, -1)));
      else {
        const id = token.slice(1, -1);
        const target = $(makeEvidenceId(id));
        if (target) {
          const link = element('a', token);
          link.href = '#' + target.id;
          link.addEventListener('click', (event) => {
            event.preventDefault();
            setTab('evidence');
            target.focus();
            target.scrollIntoView({block: 'nearest'});
          });
          node.append(link);
        } else node.append(document.createTextNode(token));
      }
      start = match.index + token.length;
    }
    node.append(document.createTextNode(text.slice(start)));
  }

  function renderProse(parent, text) {
    parent.replaceChildren();
    if (!literal(text).trim()) {
      listNote(parent, '当前没有可显示的正文。');
      return;
    }
    let pendingParagraph = [];
    let pendingList;
    let pendingTable = [];
    function flush() {
      if (pendingParagraph.length) {
        const paragraph = element('p');
        appendInline(paragraph, pendingParagraph.join('\n'));
        parent.append(paragraph);
        pendingParagraph = [];
      }
      if (pendingList) {
        parent.append(pendingList);
        pendingList = null;
      }
      if (pendingTable.length) {
        const [head, ...body] = pendingTable;
        const divider = (line) => line.every((cell) => /^:?-{2,}:?$/.test(cell));
        table(parent, '研报附表', head, body.filter((line) => !divider(line)), {compact: true});
        pendingTable = [];
      }
    }
    for (const line of text.split(/\r?\n/)) {
      const clean = line.trim();
      const heading = clean.match(/^(#{1,6})\s+(.+)$/);
      const item = clean.match(/^([-*]|\d+\.)\s+(.+)$/);
      if (!clean) flush();
      else if (heading) {
        flush();
        const title = element(heading[1].length < 3 ? 'h4' : 'h5');
        appendInline(title, heading[2]);
        parent.append(title);
      } else if (item) {
        const tag = /^\d/.test(item[1]) ? 'OL' : 'UL';
        if (pendingList?.tagName !== tag) {
          flush();
          pendingList = element(tag.toLowerCase());
        }
        const li = element('li');
        appendInline(li, item[2]);
        pendingList.append(li);
      } else if (clean.startsWith('|') && clean.endsWith('|')) {
        if (!pendingTable.length) flush();
        pendingTable.push(clean.slice(1, -1).split('|').map((value) => value.trim()));
      } else {
        if (pendingList || pendingTable.length) flush();
        pendingParagraph.push(clean);
      }
    }
    flush();
  }

  function evidenceValue(value) {
    if (value === true) return '是';
    if (value === false) return '否';
    if (Array.isArray(value)) return value.map(evidenceValue).filter(Boolean).join('、');
    if (value && typeof value === 'object') {
      return displayDetails(Object.entries(value).map(([name, data]) => [known(fieldLabels, name), evidenceValue(data)]));
    }
    return literal(value);
  }

  function renderEvidence(parent, evidence, emptyText) {
    parent.replaceChildren();
    if (!evidence.length) {
      listNote(parent, emptyText);
      return;
    }
    const list = element('ul', undefined, 'evidence-list'),seen=new Set();
    for (const record of evidence) {
      const item = element('li');
      const id = literal(record.id);
      const idNode = id ? element('code', id) : null;
      if (idNode) {
        const anchor=makeEvidenceId(id);if(!seen.has(anchor)&&!$(anchor)){item.id=anchor;seen.add(anchor);item.tabIndex=-1;}
        item.append(idNode);
      }
      item.append(element('span', literal(record.label ?? record.title) || '证据条目', 'row-label'));
      const link = sourceLink(record.url ?? record.source_url);
      if (link) item.append(link);
      const details = displayDetails([
        ['', evidenceValue(record.value)],
        ['来源', literal(record.source)],
        ['观察 / 披露', studioTime(record.as_of ?? record.filed ?? record.disclosed_date)],
        ['期间', literal(record.period ?? record.period_end)],
        ['', literal(record.unit)],
      ]);
      if (details) item.append(element('p', details));
      list.append(item);
    }
    parent.append(list);
  }

  function renderFilings(parent, filings) {
    parent.replaceChildren(element('h4', '披露与原文索引', 'subhead'));
    if (!filings.length) {
      listNote(parent, '本次未取得披露索引。');
      return;
    }
    const list = element('ul', undefined, 'evidence-list');
    for (const filing of filings) {
      const item = element('li');
      const label = literal(filing.title ?? filing.form) || '披露文件';
      item.append(element('span', label, 'row-label'));
      const link = sourceLink(filing.url ?? filing.source_url, '打开披露');
      if (link) item.append(link);
      const details = displayDetails([
        ['披露日期', studioTime(filing.disclosed_date ?? filing.filed ?? filing.date ?? filing.as_of)],
        ['报告截止', literal(filing.period_end ?? filing.report_date)],
        ['来源', literal(filing.source)],
        ['', literal(filing.note ?? filing.status)],
      ]);
      if (details) item.append(element('p', details));
      list.append(item);
    }
    parent.append(list);
  }

  function renderMacro() {
    const parent = $('macro-evidence');
    const data = state.macro;
    parent.hidden = !data;
    parent.replaceChildren();
    if (!data) return;
    const body = element('div');
    renderEvidence(body, rows(data.evidence), '当前未取得宏观资料。');
    parent.append(element('h4', '宏观观察', 'subhead'), body);
    for (const warning of rows(data.warnings)) listNote(parent, describe(warning));
    listNote(parent, '宏观观察单独列示，未写入公司财务模型。');
  }

  function renderForecast(parent, report) {
    const scenarios = rows(report.scenarios);
    const forecast = [];
    for (const scenario of scenarios) {
      const label = known(scenarioLabels, scenario.id) || literal(scenario.label);
      for (const year of rows(scenario.years)) {
        forecast.push([
          label, literal(year.year), number(year.revenue), number(year.op_profit),
          number(year.net_income), number(year.eps), number(year.fcff), number(year.equity),
        ]);
      }
    }
    parent.append(element('h4', '显式期财务预测', 'subhead'));
    if (forecast.length) {
      table(parent, '年度预测 · 金额为原币元', ['情景', '财年', '营业收入', '营业利润', '净利润', '每股收益', '自由现金流', '权益'], forecast, {
        numeric: [2, 3, 4, 5, 6, 7], compact: true,
      });
    } else listNote(parent, '当前输入不足以计算显式期预测。');
    for (const scenario of scenarios) {
      const missing = rows(scenario.missing).map(fieldName).filter(Boolean);
      const label=known(scenarioLabels,scenario.id)||literal(scenario.label);
      listNote(parent,[label,statusLabel(scenario.status),literal(scenario.formula),literal(scenario.reason),missing.length?'待补：'+missing.join('、'):''].filter(Boolean).join(' · '));
    }
  }

  function renderAbsolute(parent, absolute) {
    parent.append(element('h4', '绝对估值', 'subhead'));
    if (!Object.keys(absolute).length) {
      listNote(parent, '当前没有绝对估值结果。');
      return;
    }
    const values = Object.entries(scenarioLabels).map(([key, label]) => {
      const data = entry(absolute[key]);
      return [
        ui(label), [known(methods,data.method),statusLabel(data.status)].filter(Boolean).join(' · '), number(data.per_share),
        number(data.equity_value), number(data.enterprise_value), number(data.discount_rate, percentage),
        number(data.terminal_share, percentage),
      ];
    });
    table(parent, '三档情景 · 金额为原币元', ['情景', '方法 / 状态', '每股价值', '权益价值', '企业价值', '折现率', '终值占比'], values, {
      numeric: [2, 3, 4, 5, 6], compact: true, focus: 1,
    });
    for (const [key, label] of Object.entries(scenarioLabels)) {
      const data = entry(absolute[key]);
      const missing = rows(data.missing).map(fieldName).filter(Boolean);
      const note = displayDetails([['', literal(data.reason)], ['待补', missing.join('、')]]);
      if (note) listNote(parent, label + '情景 · ' + note);
    }
    const bridge = entry(absolute.base?.bridge);
    const bridgeRows = Object.entries(bridge).map(([key, value]) => [known(fieldLabels, key), number(value)]);
    if (bridgeRows.length) {
      const details = element('details', undefined, 'section-detail');
      details.append(element('summary', '基准情景价值桥'));
      const body = element('div', undefined, 'detail-body');
      table(body, '价值桥 · 金额为原币元', ['项目', '金额'], bridgeRows, {numeric: [1]});
      details.append(body);
      parent.append(details);
    }
  }

  function renderSensitivity(parent, data) {
    parent.append(element('h4', '双变量敏感性', 'subhead'));
    const x = rows(data.x_values);
    const y = rows(data.y_values);
    const cells = rows(data.cells);
    if (!x.length || !y.length || !cells.length) {
      listNote(parent, literal(data.reason) || '输入不足，暂无法生成敏感性矩阵。');
      return;
    }
    const headers = [known(fieldLabels, data.y_key) + ' ↓ / ' + known(fieldLabels, data.x_key) + ' →', ...x.map((value) => number(value,data.x_key==='steady_fcff_factor'?numeric:percentage))];
    const values = y.map((value, index) => [number(value, percentage), ...x.map((_, column) => number(rows(cells[index])[column]))]);
    table(parent, '每股价值敏感性', headers, values, {
      numeric: x.map((_, index) => index + 1), compact: true, focus: Math.floor(y.length / 2),
    });
    const reasons=[...new Set(rows(data.cell_reasons).flatMap(row=>rows(row)).map(literal).filter(Boolean))];
    for(const reason of reasons)listNote(parent,'无法计算的组合：'+reason);
  }

  function renderOtherValuation(parent, relative, reverse) {
    parent.append(element('h4', '相对估值', 'subhead'));
    const peerStats = Object.entries(entry(relative.multiples)).map(([name, value]) => [name, number(value)]);
    const peerValue = Object.entries(entry(relative.per_share)).map(([name, value]) => [name, number(value)]);
    const relNote = displayDetails([
      ['', known(methods, relative.metric)], ['可比公司', literal(relative.peer_count)], ['', literal(relative.reason)],
    ]);
    listNote(parent, relNote || statusLabel(relative.status));
    table(parent, '同行倍数区间', ['统计量', '倍数'], peerStats, {numeric: [1]});
    table(parent, '同行估值 · 每股价值', ['分位', '每股价值'], peerValue, {numeric: [1]});
    table(parent,'纳入比较样本',['标的','倍数','分子','分母'],rows(relative.peers).map(p=>[literal(p.symbol),number(p.multiple),number(p.numerator),number(p.denominator)]),{numeric:[1,2,3],compact:true});
    table(parent,'排除样本',['标的','原因'],rows(relative.excluded).map(p=>[literal(p.symbol),literal(p.reason)]),{compact:true});
    parent.append(element('h4', '反向估值', 'subhead'));
    listNote(parent, displayDetails([['', known(methods, reverse.method)], ['', literal(reverse.reason)]]) || statusLabel(reverse.status));
    const reverseValues = Object.entries(entry(reverse.metrics)).map(([name, value]) => [
      known(fieldLabels, name), /^(?:implied_(?:growth|margin|roe)|required_terminal_(?:roe|roic)|terminal_growth|terminal_roe|terminal_roic|discount_rate)$/.test(name) ? number(value, percentage) : evidenceValue(value),
    ]);
    table(parent, '市价隐含条件', ['指标', '结果'], reverseValues);
  }

  function renderValuation(report) {
    const parent = $('valuation-content');
    const valuation = entry(report.valuation);
    parent.replaceChildren();
    renderHistorical(parent,report);
    renderForecast(parent, report);
    renderAbsolute(parent, entry(valuation.absolute));
    renderSensitivity(parent, entry(valuation.sensitivity));
    renderOtherValuation(parent, entry(valuation.relative), entry(valuation.reverse));
  }

  const endpointId = /^[a-f0-9]{32}$/;
  const pendingKey = 'beyondprice.research-studio.pending.v1';
  function loadPending() {
    try {
      const data = entry(JSON.parse(localStorage.getItem(pendingKey) || '{}'));
      return Object.fromEntries(Object.entries(data).filter(([key, id]) => endpointId.test(key) && endpointId.test(id)).slice(-40));
    } catch { return {}; }
  }
  const pendingWrites = loadPending();
  function rememberWrite(draftId, id) {
    if (id === null) delete pendingWrites[draftId];
    else pendingWrites[draftId] = id;
    try { localStorage.setItem(pendingKey, JSON.stringify(pendingWrites)); } catch { /* only local non-secret IDs; no model payloads */ }
  }

  function renderHistorical(parent, report) {
    const historical = rows(report.history);
    parent.append(element('h4', '历史财务与行业驱动', 'subhead'));
    if (!historical.length) { listNote(parent, '暂无可计算历史财务。'); return; }
    const keys = ['revenue', 'op_profit', 'net_income', 'equity', 'ocf', 'capex', 'shares'];
    table(parent, '年度财务（金额为原币元，股数为股）', ['财年', ...keys.map(k => known(fieldLabels, k))],
      historical.map(r => [String(r.year), ...keys.map(k => number(r[k]))]),
      {numeric:keys.map((_, i) => i+1), compact:true});
    const dr = rows(driverFields[report.industry]);
    if (dr.length) table(parent, '行业驱动（采用原始披露单位）', ['财年', ...dr.map(k=>known(fieldLabels,k))],
      historical.map(r=>[String(r.year), ...dr.map(k=>number(r[k], k==='direct_mix'?percentage:numeric))]),
      {numeric:dr.map((_,i)=>i+1),compact:true});
    const linked = historical.map(r => [String(r.year), literal(r.period_end), literal(r.disclosed_date), rows(r.evidence_ids).join('、')]);
    table(parent, '披露时点与证据编号', ['财年', '财年截止', '披露日期', '证据编号'], linked, {compact:true});
  }

  function renderFinancialAudit(parent, audit) {
    parent.append(element('h4','财务勾稽与异常检查','subhead'));
    listNote(parent,'本节来自确定性模型计算，不代表已独立验证原始年报或审计全部断言。');
    const history=rows(audit.history);
    for(const row of history){
      const metrics=entry(row.metrics);
      const values=Object.entries(metrics).map(([k,v])=>[known(fieldLabels,k), number(v,/margin|roe|ratio|yoy/.test(k)?percentage:numeric)]);
      const block=element('details',undefined,'section-detail');
      block.append(element('summary',String(row.year)+' 财年指标'));
      const body=element('div',undefined,'detail-body');
      table(body,'历史财务质量指标',['指标','计算结果'],values,{numeric:[1]});
      for(const flag of rows(row.flags))listNote(body,describe(flag.message));
      if(rows(row.evidence_ids).length)listNote(body,'关联证据 '+row.evidence_ids.join('、'));
      block.append(body);parent.append(block);
    }
    const checks=rows(audit.checks).map(c=>[literal(c.year),known({'balance_sheet':'资产负债表勾稽','cash_rollforward':'现金滚动勾稽'},c.key),statusLabel(c.status),number(c.residual),rows(c.missing).map(fieldName).join('、')]);
    if(checks.length)table(parent,'公式勾稽 · 差额为原币元',['财年','检查','状态','差额','缺项'],checks,{numeric:[3],compact:true});
    for(const flag of rows(audit.flags))listNote(parent,[literal(flag.year),known(scenarioLabels,flag.scenario),literal(flag.message)].filter(Boolean).join(' · '));
    if(!history.length&&!checks.length)listNote(parent,'当前没有可复核的历史勾稽结果。');
  }

  function renderReviewBlock(parent, review, title) {
    const data=entry(review);
    parent.append(element('h4',title,'subhead'));
    if(!Object.keys(data).length){listNote(parent,'暂未取得核查回执。');return;}
    listNote(parent,'状态：'+statusLabel(data.status)+' · 只检查关联证据与可自动核查的规则，不等同独立事实核验。');
    const checks=rows(data.checks).map(check=>[literal(check.key),statusLabel(check.status),literal(check.message)]);
    if(checks.length)table(parent,'正文检查',['检查项','状态','说明'],checks,{compact:true});
    const unknown=rows(data.unknown_citations).map(literal).filter(Boolean);
    if(unknown.length)listNote(parent,'未找到对应条目：'+unknown.join('、'));
    if(present(data.cited_evidence)||present(data.total_evidence))listNote(parent,'引用证据 '+describe(data.cited_evidence)+' / '+describe(data.total_evidence)+'；数量不证明引用内容正确。');
  }

  function renderReview(pack) {
    const parent=$('review-checks');parent.replaceChildren();
    const audit=entry(pack.result.audit), base=entry(pack.review);
    showPill($('review-status'),base.status||audit.status||'blocked');
    renderFinancialAudit(parent,audit);
    renderReviewBlock(parent,base,'系统正文核查');
    if(pack.ai_review)renderReviewBlock(parent,pack.ai_review,'AI 草稿核查');
    if(state.review&&state.review!==pack.ai_review)renderReviewBlock(parent,state.review,'本地自备正文核查');
  }

  function renderAI(pack) {
    const ai=entry(pack.ai);
    const output=$('ai-write-details'), parent=$('ai-draft');
    const has=typeof ai.answer==='string'&&ai.answer.trim();
    output.hidden=!has;parent.replaceChildren();
    const evidenceParent=$('ai-evidence');evidenceParent.replaceChildren();evidenceParent.hidden=!rows(ai.evidence).length;
    if(rows(ai.evidence).length){const heading=element('h4','AI 草稿附带证据','subhead'),list=element('div');renderEvidence(list,rows(ai.evidence),'暂无附带证据。');evidenceParent.append(heading,list);}
    if(has){
      const incomplete=ai.incomplete===true||ai.quality_meta?.incomplete===true;
      $('ai-model-status').textContent=displayDetails([['模型',literal(ai.model)],['时间',studioTime(ai.created_at)],['',incomplete?'回复不完整；保留已接收部分':'生成内容仍需人工复核']]);
      renderProse(parent,ai.answer);output.open=true;
    } else $('ai-model-status').textContent='';
    const pending=state.draftId&&pendingWrites[state.draftId];
    if(pending&&has&&(ai.id===pending||ai.turn_id===pending))rememberWrite(state.draftId,null);
    renderVerdict(pack);refreshDocument();syncControls();
  }

  function firstSection(text) {
    const lines=literal(text).split(/\r?\n/);
    const heading=lines.findIndex(line=>/^#{1,3}\s+结论与分歧\s*$/.test(line.trim()));
    if(heading<0)return '';
    const start=heading+1;
    const end=lines.findIndex((line,index)=>index>=start&&/^#{1,6}\s+/.test(line.trim()));
    return lines.slice(start,end<0?undefined:end).join('\n').trim();
  }

  function renderVerdict(pack) {
    const checked=pack.ai_review?.status==='reviewable' && !pack.ai?.incomplete;
    const conclusion=checked ? firstSection(pack.ai?.answer) : '';
    const history=rows(pack.result.history).at(-1);
    const draft=firstSection(pack.report);
    const defaultLine=history&&present(history.revenue)
      ? String(history.year)+' 财年收入 '+number(history.revenue)+' '+pack.result.currency+'。'+
        (present(history.net_income)?' 归母净利润 '+number(history.net_income)+' '+pack.result.currency+'。':'')+
        ' '+rows(history.evidence_ids).map(id=>'['+id+']').join(' ')
      : '当前资料尚不足以形成公司业绩结论。';
    renderProse($('verdict'),conclusion||defaultLine+(draft?'\n\n'+draft:''));
    $('verdict-source').textContent=ui(conclusion?'AI 统一结论 · 待人工复核':pack.ai?'当前显示本地复算结论 · AI 草稿待审核':'本地复算结论');
  }

  function reportBlocks(pack) {
    const blocks=[
      {type:'Title',text:$('report-title').textContent+' 深度研究报告'},
      {type:'Normal',text:'价格之外 / '+literal(pack.origin)+' / '+studioTime(pack.created_at)+' / '+pack.draft_id},
      {type:'Heading1',text:'统一结论'},
      {type:'Normal',text:$('verdict-source').textContent+'\n'+$('verdict').innerText.trim()},
    ];
    function prose(text){
      for(const line of literal(text).split(/\n+/)){
        const headline=line.match(/^#{1,6}\s+(.+)$/);
        if(headline)blocks.push({type:'Heading2',text:headline[1]});
        else if(line.trim())blocks.push({type:'Normal',text:line});
      }
    }
    blocks.push({type:'Heading1',text:'研究正文'});
    if(pack.ai?.answer){
      blocks.push({type:'Normal',text:'AI 草稿 / '+literal(pack.ai.model)+(pack.ai.incomplete?' / 尚未完成':' / 待人工复核')});
      prose(pack.ai.answer);
      blocks.push({type:'Heading1',text:'本地复算结果'});
    }
    prose(pack.report);
    blocks.push({type:'Heading1',text:'财务、预测与估值'});
    for(const item of $('valuation-content').querySelectorAll('h4,h5,p,table')){
      if(item.tagName==='TABLE'){
        const values=Array.from(item.rows,row=>Array.from(row.cells,cell=>cell.textContent.trim()));
        if(values.length)blocks.push({type:'table',rows:values});
      }else if(item.textContent.trim()){
        blocks.push({type:item.tagName==='P'?'Normal':'Heading2',text:item.textContent.trim()});
      }
    }
    blocks.push({type:'Heading1',text:'审核与资料边界'});
    for(const warning of rows(pack.warnings))blocks.push({type:'Normal',text:warning});
    for(const review of [pack.review,pack.ai_review]){
      for(const check of rows(review?.checks))blocks.push({type:'Normal',text:statusLabel(check.status)+' / '+literal(check.message??check.detail)});
    }
    blocks.push({type:'Heading1',text:'证据目录'});
    for(const e of rows(pack.evidence)){
      const link=safeUrl(e.url??e.source_url);
      let value=['public_macro','issuer_observation'].includes(e.kind)?evidenceValue(e.value):'';
      if(e.kind==='normalized_history'||e.kind==='reference_price'){
        try{
          const data=entry(JSON.parse(e.value));
          const wanted=e.kind==='reference_price'?['price','date','currency']:['revenue','op_profit','net_income','ocf','capex'];
          value=wanted.filter(key=>present(data[key])).map(key=>
            (known(fieldLabels,key)||key)+' '+literal(data[key])).join(' / ');
        }catch{}
      }
      blocks.push({type:'Normal',text:[ '['+e.id+'] '+e.label,e.source,studioTime(e.as_of),literal(e.period),
        [value,literal(e.unit)].filter(Boolean).join(' '),link].filter(Boolean).join('\n')});
    }
    for(const f of rows(pack.filings)){
      const link=safeUrl(f.url??f.source_url);
      if(link)blocks.push({type:'Normal',text:[f.title??f.form,studioTime(f.as_of),link].filter(Boolean).join('\n')});
    }
    return blocks;
  }

  function fillDocument(host,blocks){
    host.replaceChildren();
    for(const block of blocks){
      if(block.type==='table'){
        table(host,'报告数据',block.rows[0],block.rows.slice(1),{compact:true});
      }else{
        const tags={Title:'h1',Heading1:'h2',Heading2:'h3',Normal:'p'};
        const node=element(tags[block.type],block.text);
        if(block.text.includes('\n'))node.classList.add('preserve-lines');
        host.append(node);
      }
    }
  }

  function refreshDocument() {
    if(state.pack&&!$('report-preview').hidden)fillDocument($('preview-content'),reportBlocks(state.pack));
  }

  function showPreview(open,focus=true) {
    if(open&&!state.pack)return;
    $('report-preview').hidden=!open;
    document.querySelector('.preview-divider').hidden=!open;
    $('open-preview').setAttribute('aria-expanded',String(open));
    if(open)refreshDocument();
    if(focus)(open?$('preview-content'):$('open-preview')).focus({preventScroll:true});
  }

  function downloadWord(){
    if(!state.pack||state.request||state.dirty||state.stale||!window.BPResearchDocument)return;
    const link=element('a'), blob=window.BPResearchDocument.make(reportBlocks(state.pack));
    const url=URL.createObjectURL(blob);
    link.href=url;
    link.download='BeyondPrice-'+literal(state.pack.result.symbol).replace(/[^A-Za-z0-9._-]/g,'_')+'-'+state.pack.draft_id+'.docx';
    document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),3000);
  }

  function printDocument(){
    if(!state.pack||state.request||state.dirty||state.stale)return;
    fillDocument($('print-document'),reportBlocks(state.pack));
    document.body.classList.add('bp-print-report');
    try{window.print();}finally{document.body.classList.remove('bp-print-report');}
  }

  function adjustableLayout(){
    const keys=['controls-width','controls-height','results-height','preview-width','preview-height'];
    const key='beyondprice.research-layout.v1';
    const grid=document.querySelector('.workspace-grid');
    let stored={};
    try{stored=entry(JSON.parse(localStorage.getItem(key)));}catch{}
    function apply(save){
      const sizes={};
      for(const name of keys){
        sizes[name]=$(name).valueAsNumber;
        const prop=name.replace(/^controls/,'control').replace(/^results/,'result');
        grid.style.setProperty('--'+prop,sizes[name]+'px');
      }
      for(const divider of grid.querySelectorAll('[data-resize]')){
        const range=$(divider.dataset.resize);
        for(const [a,v] of [['valuemin',range.min],['valuemax',range.max],['valuenow',range.value]])divider.setAttribute('aria-'+a,v);
      }
      if(save)try{localStorage.setItem(key,JSON.stringify(sizes));}catch{}
    }
    for(const name of keys){
      if(Number.isSafeInteger(stored[name]))$(name).value=stored[name];
      $(name).addEventListener('input',()=>apply(true));
    }
    for(const handle of grid.querySelectorAll('[data-resize]')){
      const range=$(handle.dataset.resize), direction=handle.dataset.resize==='preview-width'?-1:1;
      let origin;
      handle.addEventListener('pointerdown',event=>{
        if(event.button!==0||origin)return;
        origin={x:event.clientX,width:range.valueAsNumber,pointer:event.pointerId};
        handle.setPointerCapture(event.pointerId);
        handle.focus({preventScroll:true});event.preventDefault();
      });
      handle.addEventListener('pointermove',event=>{
        if(!origin||event.pointerId!==origin.pointer)return;
        range.value=origin.width+direction*(event.clientX-origin.x);
        apply(true);
      });
      handle.addEventListener('lostpointercapture',()=>{origin=null;});
      handle.addEventListener('keydown',event=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
        event.preventDefault();
        range.value=event.key==='Home'?range.min:event.key==='End'?range.max:
          range.valueAsNumber+(event.key==='ArrowLeft'?-1:1)*direction*12;
        apply(true);
      });
    }
    $('reset-layout').addEventListener('click',()=>{
      for(const name of keys)$(name).value=$(name).defaultValue;
      apply(true);
    });
    apply(false);
  }

  function renderMeta(pack) {
    const report=pack.result, origin=literal(pack.origin)||'来源待核验';
    const demo=report.synthetic===true||pack.draft?.synthetic===true;
    $('report-overline').textContent=demo?'纯合成示例 · 非真实数据':'公司深度研究';
    $('report-title').textContent=[literal(report.symbol),known(industryLabels,report.industry)].filter(Boolean).join(' · ');
    showPill($('report-status'),pack.review?.status||report.audit?.status||'blocked',demo?'纯合成示例':statusLabel(pack.review?.status||report.audit?.status||'blocked'));
    const meta=$('report-meta');meta.replaceChildren();
    for(const [k,v] of [
      ['来源',demo?'纯合成数据':origin],['来源状态',sourceReviewLabel(pack.source_status)],['币种',literal(report.currency)],
      ['资料截止',literal(report.as_of)],['参考价格',number(report.valuation?.price)+' '+literal(report.currency)],
      ['价格日期',literal(report.valuation?.price_date)],['模型版本',literal(report.version)],
      ['保存时间',studioTime(pack.created_at)],['本地草稿编号',literal(pack.draft_id)]
    ]){
      const row=element('div');row.append(element('dt',k),element('dd',describe(v)));meta.append(row);
    }
    const warning=rows(pack.warnings).concat(rows(report.notes));
    if(demo)warning.unshift('纯合成示例用于理解模型，不代表实际公司、真实财务或投资结果。');
    if(report.valuation?.discount_timing)warning.push(report.valuation.discount_timing);
    const list=$('report-warnings');list.replaceChildren(...[...new Set(warning.map(literal).filter(Boolean))].map(v=>element('li',v)));
    list.hidden=!list.childElementCount;
  }

  function validatePack(value) {
    const p=entry(value);
    if(!endpointId.test(literal(p.draft_id))||!p.draft||!p.result||typeof p.report!=='string'||!Array.isArray(p.evidence)||!Array.isArray(p.result.history)||!Array.isArray(p.result.scenarios)||!Object.hasOwn(industryLabels,p.result.industry))throw new Error('服务返回的研报格式无法核对。');
    return p;
  }
  function acceptPack(value, options={}) {
    const pack=validatePack(value);
    state.draftId=pack.draft_id;state.pack=pack;state.result=pack.result;
    state.draft=normalizeDraft(pack.draft);state.source=literal(pack.origin);state.schema=rows(pack.result.assumption_schema);
    state.dirty=false;state.stale=false;state.scenario='base';state.aiDraft=pack.ai||null;state.review=null;state.macro=null;
    $('review-text').value='';$('reviewed-text').replaceChildren();$('review-text-details').hidden=true;
    $('symbol').value=literal(pack.result.symbol);$('industry').value=literal(pack.result.industry);
    renderEditor();
    $('empty-state').hidden=true;$('report-view').hidden=false;
    renderMeta(pack);
    $('ai-evidence').replaceChildren();
    $('macro-evidence').replaceChildren();
    renderEvidence($('company-evidence'),rows(pack.evidence),'当前未取得可核对的证据目录。');
    renderFilings($('filings-list'),rows(pack.filings));
    renderMacro();renderAI(pack);
    renderProse($('report-body'),pack.report);
    renderValuation(pack.result);renderReview(pack);
    setTab(options.tab||'brief');refreshDocument();syncControls();
  }

  function setTab(name, focus=false) {
    if(!['brief','value','evidence','review'].includes(name))return;
    for(const id of ['brief','value','evidence','review']){
      const tab=$('tab-'+id),panel=$('panel-'+id),selected=id===name;
      tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;panel.hidden=!selected;
      if(focus&&selected)tab.focus();
    }
    state.tab=name;
  }
  function setStatus(message,label) {
    if(label)$('state-label').textContent=ui(label);
    $('run-status').textContent=ui(message||'');
  }
  function showError(message) {const e=$('run-error');e.textContent=ui(message||'');e.hidden=!message;}
  function syncControls() {
    const busy=!!state.request, ready=!!state.pack&&!state.dirty&&!state.stale, pending=state.draftId&&pendingWrites[state.draftId];
    for(const id of ['load-demo','start-manual','company-submit','history-open','history-refresh','symbol','industry','input-json','sec-json','history-picker'])$(id).disabled=busy;
    $('load-json').disabled=busy||!$('input-json').files?.length;$('load-sec').disabled=busy||!$('sec-json').files?.length;
    $('history-open').disabled=busy||!endpointId.test($('history-picker').value);
    $('evaluate').disabled=busy||!state.draft;
    $('editor').querySelectorAll('input,select,button').forEach(node=>{if(node.id!=='evaluate')node.disabled=busy||node.dataset.locked==='true';});
    $('cancel').hidden=!busy;document.querySelector('.results').setAttribute('aria-busy',String(busy));
    for(const id of ['export-report','print-report','export-word','open-preview'])$(id).disabled=!ready||busy;
    $('load-context').disabled=!ready||busy||state.draft?.synthetic===true||!$('company-context-json').files?.length;
    $('company-context-json').disabled=!ready||busy||state.draft?.synthetic===true;
    $('load-macro').disabled=!ready||busy;$('run-review').disabled=!ready||busy||!$('review-text').value.trim();
    const synthetic=state.result?.synthetic===true||state.draft?.synthetic===true;
    $('write-ai').disabled=!ready||busy||synthetic||!!pending;
    $('ai-pending').hidden=!pending;$('check-write').disabled=busy||!ready||!pending;
    $('clear-pending').disabled=busy||!ready||!pending;
    $('stale-result').hidden=!((state.dirty||state.stale)&&state.pack);
    $('update-hint').textContent=ui(state.dirty?'输入已修改，需重新计算。':'当前输入与上次计算一致。');
    if(synthetic)$('write-ai').title=ui('纯合成示例不发送给真实模型。');else $('write-ai').title='';
  }
  function problem(response,payload) {
    const raw=literal(payload?.error?.message ?? payload?.message);
    const msg=raw?raw.slice(0,600):'请求未完成，请检查本机服务和输入。';
    return Object.assign(new Error(msg),{status:response.status,code:literal(payload?.error?.code??payload?.code)});
  }
  async function requestLocal(path,payload,signal) {
    const options={mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal,headers:{'X-BeyondPrice-Desktop':'1','Accept':'application/json'}};
    if(payload!==undefined){options.method='POST';options.headers['Content-Type']='application/json';options.body=JSON.stringify(payload);}
    const response=await fetch(path,options);
    let data;
    try{data=await response.json();}catch{throw new Error('服务未返回有效 JSON。');}
    if(!response.ok)throw problem(response,data);
    return data;
  }
  async function runAction(payload, message, apply, options={}) {
    if(state.request)return;
    state.inputEpoch++;
    const ticket={controller:new AbortController(),action:payload.action};
    state.request=ticket;showError('');setStatus(message,'处理中');syncControls();
    try {
      const response=await requestLocal(endpoint,payload,ticket.controller.signal);
      if(state.request!==ticket)return;
      const outcome=apply(response);
      setStatus(outcome?.message||options.done||'操作完成。',outcome?.label||'已完成');
    } catch(error){
      if(state.request!==ticket)return;
      if(state.pack&&['company','example','evaluate','sec_import','get'].includes(payload.action))state.stale=true;
      if(ticket.controller.signal.aborted){
        showError('已停止等待。服务端可能仍在处理，请先检查本地历史，不要盲目重新调用。');
        setStatus('结果待确认。','已取消等待');
      }else{
        showError((error instanceof TypeError?'无法连接本机服务。':literal(error.message)||'请求失败。')+(payload.action==='write'?' 不会自动重新发送，请查询已保存结果。':''));
        setStatus('未确认本次结果。','未完成');
      }
    } finally{
      if(state.request===ticket){state.request=null;syncControls();}
      if(options.history)void refreshHistory();
    }
  }
  async function refreshHistory() {
    if(state.historyRequest)return;
    const ticket={controller:new AbortController()};state.historyRequest=ticket;
    const picker=$('history-picker'),prior=picker.value;
    $('history-note').textContent=ui('正在读取本地研报历史…');
    try{
      const data=await requestLocal(endpoint,{action:'history'},ticket.controller.signal);
      if(state.historyRequest!==ticket)return;
      const items=rows(data.items).filter(x=>endpointId.test(literal(x.draft_id))).slice(0,100);
      const variants=items.map(item=>option(item.draft_id,[literal(item.symbol),known(industryLabels,item.industry),literal(item.origin),studioTime(item.created_at)].filter(Boolean).join(' · ')));
      picker.replaceChildren(option('','选择已保存的研报'),...variants);
      if(items.some(item=>item.draft_id===prior))picker.value=prior;
      else if(items.some(item=>item.draft_id===state.draftId))picker.value=state.draftId;
      $('history-note').textContent=items.length?String(items.length)+' '+ui('份本地记录'):ui('尚无本地已保存研报。');
    }catch(error){if(state.historyRequest===ticket)$('history-note').textContent=ui('本地研报历史暂不可读，请手动刷新。');}
    finally{if(state.historyRequest===ticket){state.historyRequest=null;syncControls();}}
  }
  function makeDraft() {
    // Whitelist the model inputs: local import may not inject an AI request or external URL.
    const source=state.draft||{},draft={};
    for(const key of ['symbol','industry','currency','synthetic','as_of','price','price_date','history','assumptions','peers','manual_source'])if(Object.hasOwn(source,key))draft[key]=structuredClone(source[key]);
    return draft;
  }
  function validSymbol(raw) {return /^[A-Za-z0-9][A-Za-z0-9._:-]{0,31}$/.test(raw);}
  function currentSymbol() {const symbol=$('symbol').value.trim().toUpperCase();if(!validSymbol(symbol)){showError('请填写有效的公司证券代码（最多 32 个字符）。');$('symbol').focus();return null;}return symbol;}
  function requireReplace() {
    return !state.dirty||window.confirm(ui('尚有未重新计算的输入。确定切换研究对象并放弃这些未保存输入？'));
  }
  async function readFile(input,maxBytes) {
    const file=input.files?.[0];
    if(!file)throw new Error('请先选择 JSON 文件。');
    if(file.size>maxBytes)throw new Error('文件超过本入口允许的大小。');
    let data;
    try{data=JSON.parse(await file.text());}catch{throw new Error('JSON 文件无法解析。');}
    if(!data||Array.isArray(data)||typeof data!=='object')throw new Error('JSON 顶层需为对象。');
    return data;
  }
  function evaluateDraft() {
    if(!state.draft||state.request)return;
    const draft=makeDraft();
    if(!validSymbol(literal(draft.symbol))||!['CNY','USD'].includes(draft.currency)){showError('请核对证券代码和 CNY / USD 币种。');return;}
    void runAction({action:'evaluate',draft,...(state.draftId?{draft_id:state.draftId}:{})},'正在重算三档情景与审计...',acceptPack,{history:true,done:'研报草稿已保存并重新计算。'});
  }
  function openDraft(id, verifyPending=false) {
    if(!endpointId.test(id)||!requireReplace())return;
    void runAction({action:'get',draft_id:id},'正在读取已保存研报...',response=>{
      acceptPack(response,{tab:verifyPending?'brief':undefined});
      if(verifyPending&&pendingWrites[id])showError('尚未查到该次 AI 回复。请稍后再次查询，不会自动发起新的模型请求。');
    },{done:'已读取本地研报。'});
  }
  async function openWriteDialog() {
    if(state.request||state.dirty||state.stale||!state.draftId||state.result?.synthetic===true||pendingWrites[state.draftId])return;
    const dialog=$('write-dialog'),picker=$('write-profile'),confirm=$('confirm-write');
    const draftId=state.draftId;state.dialogDraft=draftId;state.profiles=[];
    picker.replaceChildren();picker.disabled=true;confirm.disabled=true;
    $('profile-status').textContent=ui('正在读取已配置模型…');
    dialog.showModal();
    try{
      const data=await requestLocal(modelEndpoint,undefined,AbortSignal.timeout(10000));
      if(!dialog.open||state.dialogDraft!==draftId||state.draftId!==draftId)return;
      state.profiles=rows(data.profiles).filter(p=>endpointId.test(literal(p.id))&&typeof p.model==='string'&&(p.key_configured===true||p.credential==='none'));
      picker.replaceChildren(...state.profiles.map(p=>option(p.id,[literal(p.label),literal(p.model)].filter((v,i,a)=>v&&a.indexOf(v)===i).join(' · '))));
      if(state.profiles.some(p=>p.id===data.default_id))picker.value=data.default_id;
      picker.disabled=!state.profiles.length;confirm.disabled=!state.profiles.length;
      $('profile-status').textContent=ui(state.profiles.length?'请选择模型。仅在确认发送后调用。':'没有可用模型。请先在模型设置中配置。');
    }catch{if(dialog.open&&state.dialogDraft===draftId)$('profile-status').textContent=ui('暂时无法读取本机模型配置。');}
  }
  function confirmAI() {
    const dialog=$('write-dialog'),draftId=state.draftId,profile=state.profiles.find(p=>p.id===$('write-profile').value);
    if(state.request||state.dirty||state.stale||!draftId||state.dialogDraft!==draftId||!profile||state.result?.synthetic===true||pendingWrites[draftId])return;
    const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
    rememberWrite(draftId,id);dialog.close();
    const revision=endpointId.test(literal(profile.model_revision))?profile.model_revision:null;
    void runAction({action:'write',draft_id:draftId,turn_id:id,profile_id:profile.id,consent:true,...(revision?{model_revision:revision}:{})},'正在生成 AI 研报草稿...',response=>{
      if(response?.draft_id!==draftId||state.draftId!==draftId)throw new Error('模型回执未能关联当前草稿。');
      if(response.state==='pending'&&!response.ai){showError('AI 结果仍待确认。查询已保存结果，不会自动重新发送。');return {message:'模型结果待确认。',label:'处理中'};}
      if(!response.ai)throw new Error('尚未收到可保存的模型正文。');
      state.pack.ai=response.ai;state.pack.ai_review=response.review||null;state.aiDraft=response.ai;
      rememberWrite(draftId,null);renderAI(state.pack);renderReview(state.pack);setTab('brief');
    },{done:'AI 草稿已返回；需人工复核。',history:true});
  }
  function reviewText() {
    const body=$('review-text').value.trim();if(!body||!state.draftId||state.dirty||state.stale||state.request)return;
    if(body.length>50000){showError('待审核正文超过上限。');return;}
    void runAction({action:'review',draft_id:state.draftId,text:body},'正在核查本地正文...',response=>{
      if(response?.draft_id!==state.draftId||!response.review)throw new Error('审核回执未能关联当前草稿。');
      state.review=response.review;renderReview(state.pack);renderProse($('reviewed-text'),body);$('review-text-details').hidden=false;$('review-text-details').open=true;
    },{done:'本地正文核查完成；不代表独立事实验证。'});
  }
  function exportMarkdown() {
    if(state.request||state.dirty||state.stale||!state.pack)return;
    const p=state.pack, parts=[p.report];
    if(typeof p.ai?.answer==='string'&&p.ai.answer.trim())parts.push('\n## AI 草稿（待人工复核）\n\n'+p.ai.answer);
    parts.push('\n## 本地记录与证据\n\n- 草稿编号：'+p.draft_id+'\n- 来源：'+(literal(p.origin)||'待核验')+'\n- 研究用途；情景随资料和假设变动。');
    const entries=rows(p.evidence).map(e=>{
      const url=safeUrl(e.url??e.source_url);
      return '- '+describe(e.id)+' · '+describe(e.label??e.title)+(url?' · '+url:'')+' · '+literal(e.source)+' '+studioTime(e.as_of);
    });
    if(entries.length)parts.push(entries.join('\n'));
    const blob=new Blob([parts.join('\n\n')+'\n'],{type:'text/markdown;charset=utf-8'});
    const url=URL.createObjectURL(blob),anchor=element('a');
    anchor.href=url;anchor.download='BeyondPrice-'+literal(p.result.symbol).replace(/[^A-Za-z0-9._-]/g,'_')+'-'+p.draft_id+'.md';
    document.body.append(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }

  function setup() {
    localizeStatic();adjustableLayout();
    for(const [id,label] of Object.entries(industryLabels))$('industry').append(option(id,ui(label)));
    $('company-form').addEventListener('submit',event=>{
      event.preventDefault();const symbol=currentSymbol();if(!symbol||!requireReplace())return;
      void runAction({action:'company',symbol,industry:$('industry').value},'正在读取用户指定公司的公开资料...',acceptPack,{history:true,done:'公司资料与研报草稿已保存。'});
    });
    $('start-manual').addEventListener('click',()=>{if(!currentSymbol()||!requireReplace())return;state.inputEpoch++;state.draftId=null;manualCompany();});
    $('load-demo').addEventListener('click',()=>{if(requireReplace())void runAction({action:'example',industry:$('industry').value},'正在载入纯合成示例...',acceptPack,{history:true,done:'纯合成示例已载入，不代表真实公司数据。'});});
    $('evaluate').addEventListener('click',evaluateDraft);
    $('cancel').addEventListener('click',()=>state.request?.controller.abort());
    for(const id of ['input-json','sec-json'])$(id).addEventListener('change',syncControls);
    $('load-json').addEventListener('click',async()=>{
      if(state.request||!requireReplace())return;
      try{
        const token=++state.inputEpoch;
        const draft=await readFile($('input-json'),250*1024);
        if(state.request||token!==state.inputEpoch)return;
        // Imported input is treated as local user data, not an authenticated evidence pack.
        const allowed={};for(const key of ['symbol','industry','currency','synthetic','as_of','price','price_date','history','assumptions','peers','manual_source'])if(Object.hasOwn(draft,key))allowed[key]=draft[key];
        void runAction({action:'evaluate',draft:allowed},'正在计算本地导入数据...',acceptPack,{history:true,done:'本地导入研报草稿已保存。'});
      }catch(error){showError(error.message);}
    });
    $('load-sec').addEventListener('click',async()=>{
      const symbol=currentSymbol();if(state.request||!symbol||!requireReplace())return;
      try{const token=++state.inputEpoch;const companyfacts=await readFile($('sec-json'),24*1024*1024-4096);if(state.request||token!==state.inputEpoch)return;void runAction({action:'sec_import',symbol,industry:$('industry').value,companyfacts},'正在解析本地 SEC 文件...',acceptPack,{history:true,done:'本地导入资料已计算；来源尚待核验。'});}
      catch(error){showError(error.message);}
    });
    $('history-refresh').addEventListener('click',refreshHistory);
    $('history-picker').addEventListener('change',syncControls);
    $('history-open').addEventListener('click',()=>openDraft($('history-picker').value));
    $('load-macro').addEventListener('click',()=>{
      if(!state.draftId||state.dirty||state.stale)return;
      const canAttach=state.draft?.synthetic!==true;
      const payload=canAttach?{action:'macro',draft_id:state.draftId}:{action:'macro'};
      void runAction(payload,'正在读取公开宏观观察...',response=>{
        if(response.attached)acceptPack(response.pack,{tab:'evidence'});
        state.macro=entry(response);renderMacro();
      },{history:true,done:'宏观观察读取完成。已附资料可在报告证据中查看。'});
    });
    $('company-context-json').addEventListener('change',syncControls);
    $('load-context').addEventListener('click',async()=>{
      const id=state.draftId;if(!id||state.request||state.dirty)return;
      try{
        const data=await readFile($('company-context-json'),48*1024);
        if(id!==state.draftId||state.dirty||state.request)return;
        void runAction({action:'company_observations',draft_id:id,symbol:data.symbol,observations:data.observations},
          '正在检查披露日期、标的和原文链接...',p=>acceptPack(p,{tab:'evidence'}),{history:true,done:'公司披露数字已附入研报。'});
      }catch(error){showError(error.message);}
    });
    $('write-ai').addEventListener('click',openWriteDialog);
    $('close-write').addEventListener('click',()=>$('write-dialog').close());
    $('confirm-write').addEventListener('click',confirmAI);
    $('check-write').addEventListener('click',()=>{if(state.draftId)openDraft(state.draftId,true);});
    $('clear-pending').addEventListener('click',()=>{if(state.draftId&&pendingWrites[state.draftId]&&window.confirm(ui('仅清除本地待确认标记，不会撤销服务端请求。确认已经检查历史记录，并理解之后重新发送可能产生重复费用？'))){rememberWrite(state.draftId,null);syncControls();}});
    $('export-report').addEventListener('click',exportMarkdown);
    $('print-report').addEventListener('click',printDocument);
    $('export-word').addEventListener('click',downloadWord);
    $('open-preview').addEventListener('click',()=>showPreview($('report-preview').hidden));
    $('close-preview').addEventListener('click',()=>showPreview(false));
    $('report-preview').addEventListener('keydown',event=>{if(event.key==='Escape')showPreview(false);});
    $('review-text').addEventListener('input',syncControls);
    $('run-review').addEventListener('click',reviewText);
    const tabs=['brief','value','evidence','review'];
    tabs.forEach((name,index)=>{
      const node=$('tab-'+name);node.addEventListener('click',()=>setTab(name));
      node.addEventListener('keydown',event=>{const offset=event.key==='ArrowLeft'?-1:event.key==='ArrowRight'?1:0;if(offset||event.key==='Home'||event.key==='End'){event.preventDefault();setTab(event.key==='Home'?tabs[0]:event.key==='End'?tabs.at(-1):tabs[(index+offset+tabs.length)%tabs.length],true);}});
    });
    window.addEventListener('pagehide',()=>{state.request?.controller.abort();state.historyRequest?.controller.abort();});
    syncControls();void refreshHistory();
    const query=new URLSearchParams(location.search);
    const symbol=query.get('symbol');
    if(symbol&&/^(?:[0-9]{6}\.(?:SZ|SH)|[A-Z][A-Z0-9.-]{0,12})$/.test(symbol))$('symbol').value=symbol;
    const draft=query.get('draft');
    if(endpointId.test(draft??''))openDraft(draft,true);
  }
  setup();
})();
