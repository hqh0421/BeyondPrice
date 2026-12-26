# 深度研报工作台

本工作台提供可人工调整、可复算的单公司研究草稿，不是投资建议、自动交易系统或完整机构研报的承诺。先取得可核对资料，再确认行业及假设、计算情景、检查价值区间和缺失证据，最后按需由用户明确授权模型撰稿。原有简报、历史对话、账户与交易权限不变。

## 运行与数据入口

- 本地 Docker 默认不打开额外 A 股公开备源。合成示例或手工数据不需要购买数据。已有授权的备源需通过部署侧 `BP_ENABLE_PUBLIC_ASHARE_STANDBY=1` 和应用内数据源配置才能使用；留存及再分发仍受数据许可约束。
- SEC EDGAR Companyfacts/filing links：可在本地导入公开 JSON；在线读取需部署者配置 `BP_SEC_USER_AGENT` 为真实获准的组织/姓名与联系邮箱（仅用于 SEC 请求）。未配置不会在线联系 SEC。示例 `BeyondPrice Research contact@example.com` 必须替换为真实联系信息。
- 宏观证据按需读取最新公开指标：BLS、美国财政部日度收益率、美联储、世界银行及国家统计局发布索引。观察期、取数时点与可得性分开；未获取发布日期/修订历史时不能用于历史时点回测。RSS 发布索引不代表已读取正文。
- 本地导入并不代表来源真实性已验证；人工修改原值后不能继续沿用旧证据。身份、币种、报告期、修订、股本口径不一致时拒绝或提示缺口。
- 外部读取为只读、有界请求、短期进程缓存；模型仅在用户显式确认后调用，不发送附件、账户或未经授权原始文件。无任意 URL 或私网地址绕过。

## 建模与估值

六类行业：制造、消费、银行、半导体、软件、资源。预测需要明示历史锚点及乐观/基准/悲观各档假设。绝对估值按行业选取适用模型（FCFF 折现、银行剩余收益、资源储量模型），可比估值显示 PE/PB/EV-收入等口径和样本，缺失时不出伪结果。折现率、永续增长率、净债务和股本需独立输入。合成示例不触发模型。审核检查数字、日期、证据引用及不完整项，但不替代人工审核。

## 官方免费数据依据与边界

| 来源 | 官方依据 | 当前边界 |
| --- | --- | --- |
| SEC EDGAR | [API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [公平访问](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) | 年度 USD US GAAP 财务及披露链接，非全部行业标签与附注正文 |
| 美国 BLS | [API FAQ](https://www.bls.gov/developers/api_faqs.htm) · [版权说明](https://www.bls.gov/opub/copyright-information.htm) | 最新官方经济序列，未注册限额，无购买 |
| 美国财政部 | [收益率 XML](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) | 最新所选期限收益率，非自动估值结论 |
| 世界银行 | [指标 API](https://datahelpdesk.worldbank.org/knowledgebase/articles/898581) · [数据条款](https://data.worldbank.org/summary-terms-of-use) | 最新指标，第三方数据另核许可 |
| 国家统计局 | [RSS](https://www.stats.gov.cn/wzgl/rss/202302/t20230217_1912859.html) · [网站条款](https://www.stats.gov.cn/wzgl/202302/t20230217_1912857.html) | 发布索引，不替代原报告 |
| FRED | [API Key](https://fred.stlouisfed.org/docs/api/api_key.html) · [使用条款](https://fred.stlouisfed.org/docs/api/terms_of_use.html) | 该工作台未新增 FRED 接入 |

完整行业分部、逐季财务、管理层指引、历史一致预期及其修订、原始公告全文和专业市场数据仍需逐源建设与授权。详细研究标准见 [深度研报标准](report-standard.md)，原有投研流程见 [AI 投研](ai-research.md)。

## 验收口径

本页描述当前候选功能边界，真实上游、实际模型生成质量、数据长期授权与生产级验收不可由离线合成测试替代。实际测试结论见候选记录。

### 2026-12-26 本机候选验收

构建来源 `ee2bff1`，独立工作区合并现行双语文档。157 项 Python 测试、独立因子预算检查、Edge 1440/390 实际页面（含 UTC+8、证据、估值、审核、历史重载）以及 Docker HTTP 与重建后 SQLite 草稿持久化通过。所有模型、账户、行情与付费请求均为隔离合成验收，未调用真实 API。独立本机 8766 已通过 readiness 与工作台 HTTP 验证，现有 8765 保持健康。真实来源授权、实际模型生成质量及专业数据完整性尚待用户验收；不宣称生产发布。