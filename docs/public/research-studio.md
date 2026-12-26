# 深度研报工作台

本工作台提供可人工调整、可复算的单公司研究草稿，不是投资建议、自动交易系统或完整机构研报的承诺。先取得可核对资料，再确认行业及假设、计算情景、检查价值区间和缺失证据，最后按需由用户明确授权模型撰稿。原有简报、历史对话、账户与交易权限不变。

## 运行与数据入口

- 本地 Docker 默认不打开额外 A 股公开备源。合成示例或手工数据不需要购买数据。已有授权的备源需通过部署侧 `BP_ENABLE_PUBLIC_ASHARE_STANDBY=1` 和应用内数据源配置才能使用；留存及再分发仍受数据许可约束。
- SEC EDGAR Companyfacts/filing links：可在本地导入公开 JSON；在线读取需部署者配置 `BP_SEC_USER_AGENT` 为真实获准的组织/姓名与联系邮箱（仅用于 SEC 请求）。未配置不会在线联系 SEC。示例 `BeyondPrice Research contact@example.com` 必须替换为真实联系信息。
- 宏观证据按需读取最新公开指标：BLS、美国财政部日度收益率、美联储、世界银行及国家统计局发布索引。观察期、取数时点与可得性分开；未获取发布日期/修订历史时不能用于历史时点回测。RSS 发布索引不代表已读取正文。
- 本地导入并不代表来源真实性已验证；人工修改原值后不能继续沿用旧证据。身份、币种、报告期、修订、股本口径不一致时拒绝或提示缺口。
- 外部读取为只读、有界请求、短期进程缓存；模型仅在用户显式确认后调用，不发送附件、账户或未经授权原始文件。无任意 URL 或私网地址绕过。

## 在原 AI 投研中打开研报

打开原工作台的「AI 投研」，将输出切换到「深度研报」。现有 A 股提问、流式输出、历史对话、引用跳转和用户模型配置继续使用。旧独立工作台链接自动返回原投研页面。已保存的资料编号会随旧链接带入当前会话。

回复显示统一结论和文件操作，历史报告仍可打开同版正文。「右栏预览」查看完整报告，「下载 Word」在本地生成 DOCX，「打印 / PDF」由浏览器保存。预览栏的「尺寸」可调栏宽、预览高度和输入区高度，偏好在当前浏览器保存。窄屏采用可关闭的浮层，输入框仍可纵向调节。

## 自动取证与可选资料快照

直接向深度研报提问时，模型可从服务端给出的可用工具中选取取证方向，服务端按标的、时点和固定预算执行。默认使用已配置来源。部署者可用 `BP_RESEARCH_PUBLIC_REFERENCE_IDS` 指定少量已核对权益的本机公开披露快照，以逗号分隔编号。此入口只读同标的的明确公开披露观察，不发送附注说明、自定义假设或其他本地记录。


在原模块的「研报资料」选择已保存的公司资料，或读取一家公司现有授权的公开资料。资料可在右栏先看。以该资料发送深度研报时，原聊天只在用户确认后，将本轮问题、所选财务数字、假设及公开观察交给已配置的模型。报告使用原会话的流式、回执和复盘入口。已有模型不会自动运行。

模型计算、来源校验和本机资料接口继续提供。补充公司数字、宏观观察、手工情景及美股文件导入目前通过同源本机接口形成快照，再到聊天内选择。未在聊天组件重建此前独立页面的整套参数编辑表单。

## 建模与估值

六类行业：制造、消费、银行、半导体、软件、资源。预测需要明示历史锚点及乐观/基准/悲观各档假设。绝对估值按行业选取适用模型（FCFF 折现、银行剩余收益、资源储量模型），可比估值显示 PE/PB/EV-收入等口径和样本，缺失时不出伪结果。折现率、永续增长率、净债务和股本需独立输入。合成示例不触发模型。审核检查数字、日期、证据引用及不完整项，但不替代人工审核。

## 官方免费数据依据与边界

| 来源 | 官方依据 | 当前边界 |
| --- | --- | --- |
| SEC EDGAR | [API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [公平访问](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) | 年度和 10-Q 的 USD US GAAP 财务及披露链接，区分单季、财年累计和季度末余额。行业自定义标签与附注正文仍有限 |
| 美国 BLS | [API FAQ](https://www.bls.gov/developers/api_faqs.htm) · [版权说明](https://www.bls.gov/opub/copyright-information.htm) | 最新官方经济序列，未注册限额，无购买 |
| 美国财政部 | [收益率 XML](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) | 最新所选期限收益率，非自动估值结论 |
| 世界银行 | [指标 API](https://datahelpdesk.worldbank.org/knowledgebase/articles/898581) · [数据条款](https://data.worldbank.org/summary-terms-of-use) | 最新指标，第三方数据另核许可 |
| 国家统计局 | [RSS](https://www.stats.gov.cn/wzgl/rss/202302/t20230217_1912859.html) · [网站条款](https://www.stats.gov.cn/wzgl/202302/t20230217_1912857.html) | 发布索引，不替代原报告 |
| FRED | [API Key](https://fred.stlouisfed.org/docs/api/api_key.html) · [使用条款](https://fred.stlouisfed.org/docs/api/terms_of_use.html) | 该工作台未新增 FRED 接入 |

完整行业分部、逐季财务、管理层指引、历史一致预期及其修订、原始公告全文和专业市场数据仍需逐源建设与授权。详细研究标准见 [深度研报标准](report-standard.md)，原有投研流程见 [AI 投研](ai-research.md)。

## 验收口径

本页描述当前候选功能边界，真实上游、实际模型生成质量、数据长期授权与生产级验收不可由离线合成测试替代。实际测试结论见候选记录。

### 2026-12-26 本机候选验收

当前原 AI 投研集成版运行 `64982ad`，原 8765 服务健康、原挂载和 SEC 配置完整保留。前置 `9396091` 通过真实 SEC 苹果/微软测试（两家公司各五年年度历史；年度证据各 24 条，季度证据 24/26 条，披露索引各 12 条；三种工具均通过，重放不增加调用；模型使用 Mock，实际模型请求为零）。本轮额外完成双尺寸真实 Edge 流式合成、右栏预览与 Word 下载，隔离 Docker 完整 HTTP 与重启持久化、旧链接 GET/HEAD 请求关联和异常参数测试。真实用户模型质量与实际供应商授权仍待验收，未触发任何交易或真实付费模型。

## One research workspace / 统一投研入口

Deep report is a mode inside AI Research, not a rail module. The composer offers Auto, Quick, Standard research and Deep report; the latter exposes the existing report evidence dialog. Saved evidence and report history remain usable; legacy `/workbench/research-studio.html?draft=...` links redirect into the existing conversation rather than opening a separate app page. The real Edge regression verifies the four modes and absence of a standalone report/studio sidebar item.

深度研报是 AI 投研的对话模式，不设置单独的侧边栏模块；历史有据研报及资料保留，旧链接仅兼容跳转到对话。
