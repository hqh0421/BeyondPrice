(() => {
 'use strict';
 const defaults=Object.freeze({language:'zh-CN',zone:'Asia/Shanghai',clock:'h23',chart:'candles',volume:true,turnover:false,ma5:false,ma20:false});
 const zones=['Asia/Shanghai','Asia/Hong_Kong','Asia/Singapore','America/New_York','Europe/London','UTC','local'];
 const pick=(d,k,allowed)=>allowed.includes(d?.[k])?d[k]:defaults[k];
 const select=d=>({language:pick(d,'language',['zh-CN','en-US']),zone:pick(d,'zone',zones),clock:pick(d,'clock',['h23','h12']),chart:pick(d,'chart',['candles','line']),...Object.fromEntries(['volume','turnover','ma5','ma20'].map(k=>[k,typeof d?.[k]==='boolean'?d[k]:defaults[k]]))});
 const prefs=Object.freeze(select(window.BPWorkspace.get('display')));
 const formatter=d=>new Intl.DateTimeFormat(d.language,{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:d.clock,timeZone:d.zone==='local'?undefined:d.zone,timeZoneName:'shortOffset'});
 const fmt=formatter(prefs);
 function time(value, f=fmt){
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$/i.test(value))return value??'—';
  const d=new Date(value);return Number.isFinite(+d)?f.format(d):value;
 }
 // Asset display only. Round decimal digits without a binary float conversion.
 // Tiny nonzero values show a signed magnitude bound, never a false zero.
 function assetDecimal(value,places=2,fixed=true){
  if((typeof value!=='string'&&typeof value!=='number')||typeof value==='number'&&!Number.isFinite(value)||![2,3].includes(places))return '—';
  const raw=String(value);
  if(raw.length>128)return '—';
  const match=/^([+-]?)(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d{1,3}))?$/.exec(raw);
  if(!match)return '—';
  const [,sign,whole,frac='',exp='0']=match;
  const power=Number(exp);
  if(Math.abs(power)>100)return '—';
  const digits=whole+frac, point=whole.length+power;
  const integer=(point<=0?'0':digits.slice(0,point).padEnd(point,'0')).replace(/^0+(?=\d)/,'');
  const fraction=point<0?'0'.repeat(-point)+digits:digits.slice(point);
  const zero=!/[1-9]/.test(digits),negative=sign==='-'&&!zero;
  if(!zero&&integer==='0'&&!/[1-9]/.test(fraction.slice(0,places))){
   return (negative?'-':'')+'<0.'+'0'.repeat(places-1)+'1';
  }
  const base=BigInt(integer+fraction.slice(0,places).padEnd(places,'0'));
  const rounded=base+(Number(fraction[places]||'0')>=5?1n:0n);
  const padded=rounded.toString().padStart(places+1,'0');
  const intText=padded.slice(0,-places).replace(/\B(?=(\d{3})+(?!\d))/g,',');
  const fracText=fixed?padded.slice(-places):padded.slice(-places).replace(/0+$/,'');
  return (negative&&rounded!==0n?'-':'')+intText+(fracText?'.'+fracText:'');
 }
 function save(data){
  return window.BPWorkspace.save('display',select(data));
 }
 const tr=(zh,en)=>prefs.language==='en-US'?en:zh;
 const strings={
 "启用 A 股公开备源链（腾讯 → 新浪 → 东财）":"Enable A-share backup quotes (Tencent → Sina → Eastmoney)",
 "公开备源顺位":"Backup source order",
 "开启后可为行情、财报和公告提供备源，估值等研究工具与因子历史验证可直接查询公开来源。不读取账户。":"Enables backup quotes and filings. Research tools and factor validation may query public sources directly. No account access.",
 "AI 投研": "AI Research",
 "标的档案": "Instrument Profile",
 "观察清单": "Watchlist",
 "研究日志": "Research Journal",
 "行情": "Quotes",
 "证据对照": "Evidence Review",
 "回测": "Backtests",
 "策略": "Strategies",
 "资产总览": "Portfolio Overview",
 "账户连接": "Connections",
 "数据与设置": "Data &amp; Settings",
 "价格之外": "BeyondPrice",
 "收起侧栏": "Collapse sidebar",
 "展开侧栏": "Expand sidebar",
 "入门": "Essentials",
 "专业": "Pro",
 "专业工具": "Professional tools",
 "工作台": "Workbench",
 "工作区": "Workspace",
 "连接": "Connections",
 "我的自选": "My Watchlist",
 "管理自选": "Manage watchlist",
 "官方行情 · 只读": "Official quotes · Read-only",
 "官方数据 · 只读": "Official data · Read-only",
 "暂未接入真实公告及财报原文。": "Original filings are not connected yet.",
 "核对证据需要原始文件、披露时间和可定位的出处。": "Evidence review needs original files, disclosure times and source locations.",
 "暂无可用的回测运行数据。": "No backtest runs available.",
 "真实行情图不等于回测；完整历史覆盖、交易规则和成本未验证之前，不生成收益或绩效。": "Charts are not backtests. Results require validated history, rules and costs.",
 "暂无已发布的研究策略。": "No published research strategies.",
 "策略执行未启用。这个工作台不会下单、撤单或划转。": "Strategy execution is disabled. This workspace does not place or cancel orders, or transfer funds.",
 "暂无可汇总的资产数据。": "No portfolio data to aggregate.",
 "当前仅支持在「账户连接」中主动读取 OKX BTC/USDT 余额；券商持仓尚未接入。": "Read BTC/USDT balances on demand in Connections. Broker holdings are not connected.",
 "记录自己的观察和待核对事项。笔记只保存在当前浏览器。": "Save observations and items to verify. Notes stay in this browser.",
 "随手笔记": "Quick note",
 "输入笔记": "Enter a note",
 "保存笔记": "Save note",
 "还没有研究笔记。": "No notes yet.",
 "管理界面显示和行情来源。": "Manage display preferences and data sources.",
 "去账户连接": "Open Connections",
 "无法保存到当前浏览器，笔记未清空。": "Could not save in this browser. Your note was kept.",
 "已保存": "Saved",
 "同花顺": "HiThink",
 "A 股行情与研究数据": "A-share quotes and research",
 "OKX 公共行情": "OKX public market data",
 "加密货币 · BTC/USDT 现货 K 线": "Crypto · BTC/USDT spot candles",
 "本次服务设置": "Current service session",
 "部署端设置": "Deployment configuration",
 "无启动配置": "No startup configuration",
 "行情 API Key": "Market data API key",
 "启用 BTC/USDT 公共行情": "Enable public BTC/USDT data",
 "行情密钥不授予券商账户权限。": "Market data keys do not grant brokerage access.",
 "无需账户或密钥。关闭后不再通过这一来源取行情。": "No account or key needed. Disable to stop using the source.",
 "状态待查": "Not yet checked",
 "保存": "Save",
 "行情密钥": " market data key",
 "行情开关": " market data setting",
 "只读配置": " read-only configuration",
 "取消": "Cancel",
 "恢复启动配置": "Restore startup settings",
 "行情来源": "Market data sources",
 "选择来源，查看配置或更新密钥。": "Review a source or update its key.",
 "刷新状态": "Refresh status",
 "备用来源与行情留存": "Backup sources and quote retention",
 "银河 · 盘中快照": "Galaxy · Intraday snapshots",
 "待查": "Pending",
 "BaoStock · 盘后日线": "BaoStock · Daily bars",
 "行情留存": "Quote retention",
 "密钥不会回显或存入浏览器。此处更改在刷新后保留，重启服务后恢复部署端设置。": "Keys are not displayed or stored in the browser. Overrides survive refresh but not a service restart.",
 "已启用": "Enabled",
 "未启用": "Disabled",
 "已配置，未验证": "Configured, not verified",
 "未配置": "Not configured",
 "配置来源：": "Configured by: ",
 "。保存仅更新本地服务，不代表上游已连通。": ". Saving does not verify provider connectivity.",
 "已配置本机目录；须校验快照时间": "Local folder configured; snapshots require a time check",
 "已配置本机档案；须校验标的和日期": "Local file configured; identity and dates require checks",
 "未配置本机档案": "No local file configured",
 "部署端已启用": "Enabled at deployment",
 "正在保存…": "Saving…",
 "正在读取配置状态…": "Reading settings…",
 "配置已更新。未向提供商验证连通性。": "Settings saved. Provider connectivity was not verified.",
 "已读取本机配置状态。": "Local settings loaded.",
 "状态待确认": "Status unknown",
 "此环境未授权该操作；请刷新状态或联系部署管理员。": "Not authorized. Refresh or contact the administrator.",
 "配置未保存，请刷新状态后检查字段。": "Settings not saved. Refresh and check the fields.",
 "无法确认配置状态，请检查本地服务后点「刷新状态」。": "Could not read settings. Check the local service, then refresh.",
 "请填写有效的密钥字段。": "Enter a valid key.",
 "全球站": "Global",
 "美国 / 澳大利亚站": "US / Australia",
 "欧洲经济区站": "European Economic Area",
 "A 股行情来源，不是券商账户": "A-share data source, not a brokerage account",
 "此处不会读取或管理 A 股资金、持仓或订单；行情 API 配置仍属于数据来源。": "No access to A-share balances, holdings or orders. Manage market-data keys under Settings.",
 "启动配置": "Startup configuration",
 "· 只读": "· Read-only",
 "OKX 账户": "OKX Accounts",
 "＋ 添加账户": "+ Add account",
 "重新读取": "Reload",
 "账户和公共行情分开。新增账户仅在本机服务运行期间保留，刷新页面不丢，重启服务后需要重新录入。": "Accounts are separate from public quotes. New connections survive refresh but not a service restart.",
 "已配置账户": "Configured accounts",
 "正在读取账户列表…": "Loading accounts…",
 "没有可显示的账户": "No accounts to display",
 "使用专用 Read 密钥添加账户，分别读取各账户余额。": "Use a dedicated Read key for each account.",
 "添加只读账户": "Add read-only account",
 "替换只读密钥": "Replace read-only key",
 "重命名账户": "Rename account",
 "账户名称": "Account name",
 "注册站点": "Registration region",
 "仅填 Read 权限密钥。保存不会向 OKX 查询；读取余额时服务端会先核验权限。": "Use a Read-only key. Saving makes no request to OKX. Permissions are checked before balance retrieval.",
 "只移除本机连接，不影响交易所账户或密钥。": "Removes the local connection, not the exchange account or key.",
 "点击后才会查询这个账户的 BTC / USDT 余额。": "Read this account's BTC / USDT balance on demand.",
 "确认移除": "Confirm removal",
 "读取只读余额": "Read balance",
 "重命名": "Rename",
 "替换密钥": "Replace key",
 "移除": "Remove",
 "· 余额": "· Balance",
 "读取于": "Read at",
 "币种": "Currency",
 "权益": "Equity",
 "可用": "Available",
 "未返回 BTC 或 USDT 记录，不代表账户资产为零。": "No BTC or USDT records were returned. This does not mean the account is empty.",
 "正在校验只读权限并查询余额…": "Checking permissions and reading balance…",
 "已读取当前账户。": "Balance read for this account.",
 "已移除本机连接。": "Local connection removed.",
 "已保存。未向交易所验证连接。": "Saved. Exchange connectivity was not verified.",
 "查询太频繁，稍后再试。": "Too many requests. Try again later.",
 "未能读取，核对站点、Read 权限和网络。": "Could not read balance. Check region, Read permissions and connectivity.",
 "未确认保存。核对字段，密钥需要重新输入。": "Save not confirmed. Check the fields and re-enter the key.",
 "未能读取本机账户列表。": "Could not load connections.",
 "在此添加、切换和管理账户。": "Add, switch and manage accounts here.",
 "平台": "Platform",
 "账户管理": "Account management",
 "市场": "Markets",
 "利润表": "Income Statement",
 "资产负债表": "Balance Sheet",
 "现金流量表": "Cash Flow Statement",
 "公告": "Announcements",
 "季度利润表": "Quarterly Income Statement",
 "季度资产负债表": "Quarterly Balance Sheet",
 "季度现金流量表": "Quarterly Cash Flow Statement",
 "龙虎榜": "Exchange Trading Disclosures",
 "个股新闻": "Stock News",
 "营业收入": "Revenue",
 "营业成本": "Cost of Revenue",
 "营业利润": "Operating Profit",
 "净利润": "Net Profit",
 "归母净利润": "Net Profit Attributable to Owners",
 "基本每股收益（元/股）": "Basic EPS (CNY / share)",
 "资产总计": "Total Assets",
 "货币资金": "Cash",
 "应收账款": "Accounts Receivable",
 "负债合计": "Total Liabilities",
 "股东权益合计": "Total Equity",
 "经营现金流量净额": "Operating Cash Flow",
 "投资现金流量净额": "Investing Cash Flow",
 "筹资现金流量净额": "Financing Cash Flow",
 "购建长期资产支付现金": "Cash Paid for Long-term Assets",
 "现金及等价物净增加额": "Net Increase in Cash and Equivalents",
 "比特币": "Bitcoin",
 "简称待确认": "Name not verified",
 "OKX · 现货": "OKX · Spot",
 "沪市 A 股": "Shanghai A-share",
 "深市 A 股": "Shenzhen A-share",
 "查看": "View",
 "档案": "Profile",
 "当前浏览器无法保存，请检查存储权限后重试。": "Could not save in this browser. Check storage permissions.",
 "已在观察清单中。": "Already on the watchlist.",
 "已加入：": "Added: ",
 "已移除：": "Removed: ",
 "已恢复：": "Restored: ",
 "撤销移除": "Undo removal",
 "股票名称或代码": "Stock name or ticker",
 "输入股票名称或部分代码": "Enter a stock name or partial ticker",
 "搜索": "Search",
 "支持股票简称和部分代码匹配": "Stock names and partial tickers are supported",
 "全部": "All",
 "A 股": "A-shares",
 "加密货币": "Crypto",
 "添加标的": "Add instrument",
 "完成": "Done",
 "选择市场": "Select market",
 "BTC/USDT · OKX 现货": "BTC/USDT · OKX Spot",
 "已在清单": "Already added",
 "加入清单": "Add to watchlist",
 "股票": "Stock",
 "查看档案": "Open profile",
 "移除自选": "Remove from watchlist",
 "我的工作区": "My Workspace",
 "集中管理关注的标的，打开档案查看行情与研究资料。": "Manage instruments and open profiles for quotes and research.",
 "＋ 添加标的": "+ Add instrument",
 "按市场筛选": "Filter by market",
 "本机自选 ·": "Local watchlist ·",
 " 个<": " items<",
 "标的名称": "Instrument",
 "交易市场": "Market",
 "操作": "Actions",
 "该市场还没有自选": "No instruments in this market",
 "从第一只关注的标的开始": "Add your first instrument",
 "添加后可从这里或左侧栏打开标的档案。": "Open saved instruments from here or the sidebar.",
 "仅在此浏览器保存代码和已确认的简称，不保存提供商行情。": "Only tickers and verified names are saved in this browser, not quotes.",
 "选择研究标的": "Choose an instrument",
 "搜索一只股票，或切换到加密货币查看 BTC 现货。": "Find a stock or switch to crypto for BTC spot data.",
 "✓ 已加自选": "✓ On watchlist",
 "＋ 加入自选": "+ Add to watchlist",
 "研究资料": "Research Sources",
 "按需读取 · 独立来源": "On demand · Independent sources",
 "正在搜索 A 股…": "Searching A-shares…",
 "没有匹配的沪深 A 股，试试更完整的代码或简称。": "No matching A-shares. Try a fuller ticker or name.",
 "找到": "Found ",
 "个候选": "matches",
 "（可缩小搜索范围）": " (narrow your search)",
 "，请选择一只。": ". Select a stock.",
 "A 股搜索结果": "A-share search results",
 "＋ 加入": "+ Add",
 "搜索请求过于频繁，请稍后再试。": "Too many searches. Try later.",
 "同花顺尚未配置或暂不可用。": "HiThink is not configured or unavailable.",
 "同花顺未授权标的搜索。": "HiThink did not authorize search.",
 "请输入股票代码或名称。": "Enter a stock name or ticker.",
 "股票搜索暂时不可用，请稍后再试。": "Stock search is unavailable. Try later.",
 "OKX · BTC/USDT 现货": "OKX · BTC/USDT Spot",
 "请求已取消": "Request cancelled",
 "请求受限，稍后再试": "Rate limited. Try later",
 "当前数据源未授权此项或拒绝请求": "The source rejected this request",
 "尚无该标的可读取的 BaoStock 本机日线，或资料未通过校验": "No validated local BaoStock bars for this instrument",
 "官方接口没有返回此项资料": "The source did not return this item",
 "官方数据暂不可用": "Official data unavailable",
 "返回的标的或口径不符，未展示": "Data did not match the requested scope",
 "未能读取官方数据": "Could not read official data",
 "因限流暂停，未发出请求": "Skipped due to rate limiting",
 "正在读取…": "Loading…",
 "重新读取 BaoStock 日线": "Reload BaoStock daily bars",
 "读取 BaoStock 日线": "Read BaoStock daily bars",
 "正在核对本机日线文件…": "Checking the local file…",
 "历史日线补充 · BaoStock": "Historical daily bars · BaoStock",
 "独立展示导入的本机不复权日线，不与同花顺拼接，不作为当前报价。": "Local unadjusted history is separate from HiThink and does not replace current quotes.",
 "未提供": "Not provided",
 "接口没有返回可展示的财务项目。": "No financial items were returned.",
 "财报": "Financial Statements",
 "，可横向滚动": ", scroll horizontally",
 "报告期末": "Period End",
 "披露日期": "Disclosure Date",
 "接口没有返回可展示的公告。": "No announcements were returned.",
 "查看同花顺公告页": "Open HiThink announcement",
 "暂无可核验链接": "No verified link",
 "统计区间未提供": "Reporting window unknown",
 "本期财务事实": "Financial Highlights",
 "季度": "Quarterly",
 "年度": "Annual",
 "年度财报与公告": "Annual statements and announcements",
 "季度财报": "Quarterly statements",
 "交易异动与资讯": "Unusual trading and news",
 "公告原文与更正": "Original Filings and Corrections",
 "按北京时间完整自然日查阅；只显示已核对的披露，不提供全市场覆盖。": "Cutoffs use whole Beijing calendar days. Only verified filings are shown; coverage is limited.",
 "查截至哪一天": "As-of date",
 "查看披露版本": "Check filing version",
 "正在核对截止日…": "Checking cutoff…",
 "该标的暂未接入版本核对。": "Version checks are not available for this instrument.",
 "未能读取可校验的披露记录。": "Could not load verifiable filings.",
 "查看年报原文": "Open annual report",
 "查看更正公告": "Open correction notice",
 "公司财报与事件": "Statements and Events",
 "按同一标的查询；财报期末、披露日期和取数时间分别显示。不能替代历史时点证据。": "Period end, disclosure date and retrieval time are distinct. They do not prove point-in-time availability.",
 "财报范围": "Statements scope",
 "上交所": "Shanghai Stock Exchange",
 "深交所": "Shenzhen Stock Exchange",
 "交易日历核对": "Exchange Calendar Check",
 "已覆盖该段日期": "Coverage verified",
 "部分日期未核实": "Some dates unverified",
 "最近收盘价，缺口不连线": "Recent closes. Gaps are not connected.",
 "展示": "Showing ",
 "条收盘记录 ·": "closing observations ·",
 " 至 ": " to ",
 "来源：": "Source: ",
 "OKX 官方公开行情": "OKX public market data",
 "银河 · AmazingData": "Galaxy · AmazingData",
 "同花顺 Financial-API": "HiThink Financial-API",
 "腾讯行情": "Tencent Quote",
 "新浪财经": "Sina Finance",
 "东方财富": "Eastmoney",
 "主源未配置": "Primary not configured",
 "公开备源": "public standby",
 "A 股公开备源": "A-share public standby",
 "· 本机文件取数时间": "· Local file captured at ",
 "· 获取于": "· Retrieved at ",
 "· 行情时间": "· Quote time ",
 "· 提供商批次": "· Provider batch ",
 "主源限流": "Primary source rate-limited",
 "主源暂不可用": "Primary source unavailable",
 "同一标的的上次官方数据，非实时": "Last known official data, not live",
 "最近闭合 K 线已偏旧，非实时": "Last closed candle is stale, not live",
 "已闭合 1 小时现货 K 线（USDT）": "Closed 1-hour spot candles (USDT)",
 "不复权日 K 线（CNY）": "Unadjusted daily bars (CNY)",
 "返回序列有缺口，不画跨缺口连线，也不据此给出连续涨跌。": "The series has gaps. No lines connect across them.",
 "不含当天；没有历史时点可用性证明，不能直接用作回测证据。": "Excludes today. Point-in-time availability is unverified; not suitable as backtest evidence.",
 "条开高低收记录": "OHLC records",
 "收盘时间": "Close Time",
 "交易日": "Trading Date",
 "开": "Open",
 "高": "High",
 "低": "Low",
 "收": "Close",
 "官方接口没有返回可展示的收盘记录。": "No eligible closing bars were returned.",
 "永续合约观察": "Perpetual Futures",
 "OKX BTC/USDT 永续 · 与现货分开。只读取公开指标，不读取账户。": "Public OKX BTC/USDT perpetual indicators, separate from spot. No account access.",
 "读取持仓量与资金费率": "Read open interest and funding",
 "正在读取 OKX 永续指标…": "Loading OKX perpetual indicators…",
 "已返回": "Received",
 "部分字段缺失": "Partial data",
 "时间偏旧": "Stale timestamp",
 "暂不可用": "Unavailable",
 "· 源时间": "· Source time ",
 "未平仓量": "Open Interest",
 "资金费率": "Funding Rate",
 "预计结算费率：": "Forecast funding: ",
 "时间未提供": "Timestamp unavailable",
 "上次已结算费率：": "Last settled funding: ",
 "持仓量不是净多头；预计费率不等于实际结算。缺失项不记为零。": "Open interest is not net longs. Forecast funding is not settled funding. Missing values are not zero.",
 "报价": "Quote",
 "日线": "Daily bars",
 "现货小时线": "Hourly spot bars",
 "官方返回的最近报价：": "Last official quote: ",
 "这是先前取得的报价。": "This quote was previously retrieved.",
 "银河行情时间：": "Galaxy quote time: ",
 "没有可验证的单标的时间戳。": "No verifiable instrument timestamp.",
 "官方返回": "The official source returned ",
 "条可展示的收盘记录；最后一条为": "eligible closing bars. Last bar at ",
 "，收盘价": ", close ",
 "该序列已经偏旧。": "This series is stale.",
 "缺少可用官方数据，不能给出摘要。": "No summary without usable official data.",
 "正在读取官方数据…": "Loading official data…",
 "输入实际 A 股代码后读取。": "Enter an A-share ticker to load data.",
 "官方报价": "Official Quote",
 "该代码暂无有效报价，不推断停牌或休市。": "No valid quote. This does not establish a halt or closure.",
 "盘中快照，不是逐笔流式行情。": "Intraday snapshot, not tick streaming.",
 "批次时间不是单只股票的报价时间；不标记为实时。": "Batch time is not the stock's quote time. Not labelled live.",
 "行情研究摘要": "Market Data Summary",
 "只根据当前官方报价和已收 K 线生成固定格式摘要。不包含财报研判、模型投资建议或历史会话保存。": "A fixed summary of official quotes and closed bars. No financial analysis, model advice or saved chat.",
 "生成行情摘要": "Generate data summary",
 "还没有自选。": "No watchlist items yet.",
 "· 官方数据": "· Official data",
 "查看同一标的的报价与历史行情，按需读取财报和公告。": "View quotes, history and filings for one instrument.",
 "先选标的，再核对行情、财报和公告。开放问答与研报尚未接入。": "Select an instrument to review official data. Chat and reports are not connected.",
 "只显示官方来源的同一标的行情。": "Shows official data for the selected instrument only.",
 "如 平安、6013": "e.g. 6013",
 "支持部分代码和简称": "Supports partial tickers and stock names",
 "刷新行情": "Refresh quotes",
 "查看全部（": "View all (",
 "）</button>": ")</button>"
};

 const pattern=new RegExp(Object.keys(strings).sort((a,b)=>b.length-a.length).map(k=>k.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'gu');
 // Translate authored copy only, never user notes or data-provider payloads.
 const copy=s=>prefs.language==='en-US'?s.replace(pattern,(m,offset,all)=>{
  const cjk=/[\u3400-\u9fff]/u;
  if(cjk.test(m[0]||'')&&cjk.test(all[offset-1]||'')||cjk.test(m.at(-1)||'')&&cjk.test(all[offset+m.length]||''))return m;
  return strings[m];
 }):s;
 document.documentElement.lang=prefs.language;
 document.title=tr('价格之外 · 投研工作台','BeyondPrice · Research Workspace');
 document.querySelector('.skip').textContent=tr('跳到当前工作区','Skip to workspace');
 document.querySelector('#rail').setAttribute('aria-label',tr('工作台侧栏','Workspace sidebar'));
 // Account filters live only in this browser view. Never persist provider data.
 function filterTable(table, specs, values={}, {pageSize=0}={}){
  if(!table?.tBodies.length)return;
  const rows=Array.from(table.tBodies[0].rows);
  const box=document.createElement('div');
  box.className='bp-record-filter';
  const controls=[];
  for(const [index,label,kind,key] of specs){
   if(index<0)continue;
   const strings=rows.map(row=>row.cells[index]?.textContent.trim()||'');
   if(!strings.some(v=>v&&v!=='—'))continue;
   const field=document.createElement(kind==='select'?'select':'input');
   field.dataset.filter=key;field.setAttribute('aria-label',label);
   if(kind==='select'){
    field.add(new Option(label+' · '+tr('全部','All'),''));
    for(const v of new Set(strings))if(v&&v!=='—')field.add(new Option(v,v));
    if(values[key]&&!strings.includes(values[key]))field.add(new Option(values[key],values[key]));
   }else{field.type='search';field.placeholder=label;field.autocomplete='off';}
   field.value=values[key]||'';
   controls.push([field,strings,kind]);box.append(field);
  }
  if(!controls.length&&(!pageSize||rows.length<=pageSize))return;
  const clear=document.createElement('button'),status=document.createElement('small');
  clear.type='button';clear.textContent=tr('清除筛选','Clear filters');
  status.setAttribute('role','status');if(controls.length)box.append(clear);box.append(status);
  const nav=document.createElement('div');nav.className='bp-asset-local-pages';
  const prev=document.createElement('button'),next=document.createElement('button'),pageText=document.createElement('span');
  prev.type=next.type='button';prev.textContent=tr('上一页','Previous');next.textContent=tr('下一页','Next');
  prev.dataset.localPage='prev';next.dataset.localPage='next';pageText.setAttribute('aria-live','polite');nav.append(prev,pageText,next);
  if(pageSize)box.append(nav);
  const apply=()=>{
   const matches=rows.filter((row,i)=>controls.every(([field,strings,kind])=>{
    const value=field.value.trim();
    return !value||(kind==='select'?strings[i]===value:strings[i].toLowerCase().includes(value.toLowerCase()));
   }));
   const pages=pageSize?Math.max(1,Math.ceil(matches.length/pageSize)):1;
   const page=Math.min(pages,Math.max(1,Number(values._page)||1));
   if(pageSize)values._page=page;
   const visible=new Set(pageSize?matches.slice((page-1)*pageSize,page*pageSize):matches);
   for(const row of rows)row.hidden=!visible.has(row);
   status.textContent=tr('仅筛选已加载记录','Loaded records only')+' · '+(matches.length?matches.length+' / '+rows.length:tr('无匹配记录','No matches'));
   if(pageSize){nav.hidden=pages<2;prev.disabled=page<=1;next.disabled=page>=pages;pageText.textContent=page+' / '+pages;}
  };
  for(const [field] of controls)field.addEventListener('input',()=>{values[field.dataset.filter]=field.value;values._page=1;apply();});
  clear.onclick=()=>{for(const [field] of controls){field.value='';delete values[field.dataset.filter];}values._page=1;apply();};
  prev.onclick=()=>{values._page--;apply();};next.onclick=()=>{values._page++;apply();};
  table.closest('.conn-scroll').before(box);apply();
 }
 window.BPDisplay=Object.freeze({assetDecimal,filterTable,prefs,defaults,zones,select,preview:d=>time(new Date().toISOString(),formatter(select(d))),time,save,tr,copy});
})();
