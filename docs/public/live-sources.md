# 真实数据与数据存储

观察清单、标的档案、行情与 AI 投研页使用已配置来源的数据并标注出处。A 股填写真正的交易所代码，BTC 明确选 OKX BTC/USDT 现货，不把旧演示标的自动映射成真实标的。账户配置位于「账户连接」，只读资产和按需明细位于「资产总览」。接口不可用、未经授权、数据偏旧或缺口均独立呈现，不回落到样例也不冒充已连接。默认 Compose 不读取配置、不向外请求；本地仅 127.0.0.1，无多用户身份认证，不得对公网开放。

- 同花顺：官方扶摇行情 Key 只用于请求同花顺域名的 A 股报价／不复权日线。批次时间与标的时间分开；日线只显示当前上海日期之前的记录。不等于 A 股券商资金、持仓或订单授权。
- OKX 公开：仅 BTC/USDT 同场所现货已确认小时线，区分收线时间和取得时间，不自动获得外部可用时间。默认关闭，显式启用后只向批准的官方域名查询，不自动换地域地址、代理或数据商。
- OKX 账户仅使用 Read 权限。已加密保存的账户每 5 分钟只读更新交易账户余额，不包括资金账户。仅本次服务的连接重启后须重新录入。最新成功余额与选定账本快照加密保存在本机凭据库，不发送给模型。失败保留上次结果，按 1、2、4、8、16、30 分钟退避。
- [OKX V5](https://www.okx.com/docs-v5/en/) 持仓、普通挂单和历史只在打开分区时读取。按 SPOT、MARGIN、SWAP、FUTURES、OPTION 分页，订单按 ordId、成交按 billId 向前翻页，每页至多 50 条。近期订单 7 天，近期成交 3 天，归档均为近 3 个月，归档订单不含零成交撤单。仅短暂内存缓存，历史 120 秒、持仓和挂单 30 秒。使用同一账户、标的和订单号关联成交，时间为 UTC，手续费保留原符号和币种。
- 资产总览专业终端：A 股选定账本与 OKX 交易账户独立，按账户切换和保留本机快照状态；OKX 各币种余额独立，不换算、不合计。持仓显示源返回的未实现盈亏及保证金币种；成交显示单笔平仓盈亏原值，不是整个账户累计已实现净收益，未提供结算币种不推断、不用手续费币种替代。订单、挂单、成交保持既有产品类型、时间区间与上游游标；本地每页八行、筛选仅针对已加载记录且不重新调用接口，宽表首列固定、横向滚动。OKX 资金账户和资金流水接口未接入，A 股账本自身的资金交易流水按原契约独立展示。真实本机 HTTP + Edge 1440/390 中英文合成验收通过，三组 Edge 独立复跑、八组 Python 70/70、JS 29/29 及本机隔离 Docker 构建/重建/持久化/资源回收均通过。未连接真实账户、未交易，真实供应商待验证。
- A 股券商持仓：未接入。不能用数据服务 Key 推断持仓，也不从同花顺客户端抓取个人账户信息。

## 行情时效与网络

市场概览固定指数快照、当前已结束指数日线、BTC现货及可见宏观已共享自选后的单调度器，全局至少5秒逻辑间隔、A股时段/日历、源配置和失败保留。可见页面只提交有限短范围租约并批读本机缓存；不直接访问旧供应商接口、不自行扩展来源或保管许可。即使已有市场留存门禁开启，新增概览/宏观快照仍只保留本次服务内存；若BTC已自选，其完整概览数据共享该次合法回执，自选存储仍仅原最小字段及许可。
已保存自选采用缓存优先：唯一服务端调度、授权源、A 股日历/交易时段、BTC 独立24小时、全局至少5秒请求间隔与退避；浏览器只批读最近成功值，过期/失败/源停用明确标记。详见[行情口径与调度](professional-markets.md)。确认供应商留存许可才启用原落盘门禁，本机默认服务内存；`BP_DISABLE_WATCH_REFRESH=1` 可关闭轮转。后台不触发阈值 IM，不查询私有账户或模型。

同花顺提供 A 股[行情快照](https://fuyao.aicubes.cn/docs/quickstart/)，当前按需请求，不是逐笔推送。页面区分批次数据时间和本机接收时间。响应耗时是请求发出到收到结果的时间；批次时间差只是从供应商批次标记到本机收到的时间。当前接口没有个股逐笔时间，不承诺逐笔延迟。盘前无价时不补造，日线也不替代盘中报价。

[OKX 公开市场数据](https://www.okx.com/docs-v5/en/#order-book-trading-market-data)不需要账户密钥。本机后端以标准 TLS 直连，不使用浏览器代理、不自动探测代理；网络能否到达需在实际宿主和容器分别测试。若被服务拒绝，不切换路由、地区或数据商来绕过。1 小时 K 线只显示已收线，不叫实时成交价。

## A 股投研补充资料

在 AI 投研或标的档案中选择 A 股标的后，「读取财报与公告」串行请求同花顺最近五个合并年度的 [利润表、资产负债表和现金流量表](https://fuyao.aicubes.cn/docs/api-reference/financials/) 与 [最近 12 条公告索引](https://fuyao.aicubes.cn/docs/api-reference/news-notice/)。单表失败不影响行情或其余表；限流后停止当前批次的后续请求。只展示标的、报告期、披露日期和可用原始字段；同一报告期在三张表中的披露日期可以不同。不补零，不将回填值视为历史某时点可见，不自动计算混口径比率。公告只显示标题与日期，允许同花顺固定公告页的手动跳转，不把聚合页声明为交易所原件。

旧 A 股项目的 **BaoStock** 用来独立补充、核对已收盘不复权日线，不补盘中价格，也不和同花顺拼接。使用已有可信 SDK 的本机 Python，在项目根目录运行下列命令；需先创建已被 Git 忽略的 `.local` 目录，选一个新文件名，命令不会覆盖原文件。Docker 不调用 BaoStock，也不装 SDK；它只读取明确挂载的单标的文件。文件原取数时间超过 3 天时不显示。

```powershell
python -I -B scripts/pull-baostock-daily.py 600000.SH --output .local/bs-600000-new.json
$env:BP_BAOSTOCK_HOST_DAILY_FILE = (Resolve-Path '.local/bs-600000-new.json').Path
docker compose -f docker/compose.yaml -f docker/compose.live.yaml -f docker/compose.baostock.yaml up -d --build --wait
```

原生服务可设置 `BP_BAOSTOCK_DAILY_FILE` 指向同一文件。只面向授权的本机研究；BaoStock SDK 使用官方公开游客接口，不传任何个人 Key，快照也不作为交换所证明。网络协议及[服务方数据口径](https://www.baostock.com/)与同花顺不同。价量结果保留各自来源、交易日、取数时间；有差异时按两份数据分别核查。不要把捕获文件提交、分发或发布到 SaaS。

| 旧项目来源 | 当前用途与边界 |
| --- | --- |
| AmazingData | 可作为授权版盘中和分钟线候选。旧 SDK 会话和授权独立，先验交易日、授权、配额及部署；未复制凭证或启用。 |
| 腾讯、Sina、东方财富 | 已封装为纯标准库免 Key 在线备源（`ashare_public.py`），部署端必须设置 `BP_ENABLE_PUBLIC_ASHARE_STANDBY=1` 才能使用。设置页只在授权后允许会话内开关。个股日线不复权、以股为单位、排除当日，按稳定性排序（个股：腾讯 → 新浪 → 东财；指数快照：腾讯 → 东财 → 新浪）。另有公开财报、公告与研究工具。没有账户或持仓权限，不与主源拼接日线。 |
| 雪球 | 旧客户端依赖登录/访问会话，不搬 Cookie 或自动续期。 |
| 巨潮资讯与交易所披露 | 正式公告原件的优先来源。先建立明确标的和披露版本关联，不把公开网页视为获准批量采集或再分发的 API。 |

## 不需额外 Key 的参考来源

- **沪深交易日历**：同花顺与 BaoStock 的日线分别以对应交易所 2025–2027 年公告核对首末日之间的日期。显示计划休市、应开市但无该标的记录的日期（可能停牌）、供应商返回了休市日数据的异常。日历不能推断实时停牌或证实数据丢失，不能覆盖尚未核实的年份，也不会补行情。数据来自 [上交所 2026 年公告](https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml)及[深交所 2026 年公告](https://www.szse.cn/disclosure/notice/general/t20251222_618087.html)等官方年报式休市通知，2027年依据2026-12-23发布的[上交所上证函〔2026〕4229号](https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml)与[深交所深证会〔2026〕492号](https://stcn.com/xinpi/jg-detail.html?id=10140063)（证券时报资本市场信息披露平台刊载的交易所署名原文，未检得官网直链）。两所日期相同，调休周末仍休市；2028年及以后未核实时标记未知。页面按实际标的提供出处；不在线抓取网站。
- **BaoStock**：其[网站隐私政策](https://www.baostock.com/privacy)列出运营方为阿尔法联合（上海）软件技术有限公司。这并不证明底层行情的原始来源或再分发权。
- **免费候选的筛选**：[Ashare](https://github.com/mpquant/Ashare)包装腾讯、新浪，不增加独立来源。[AKShare](https://github.com/akfamily/akshare/blob/main/docs/special.md)定位研究使用，与东财同源端点不当作独立互证。[Tushare 日线](https://tushare.pro/document/1?doc_id=27)属于盘后、带积分的试用，不作为已开通源。[Qlib](https://github.com/microsoft/qlib/blob/main/README.md#data-preparation)暂停官方数据包，社区采集包不自动成为授权源。旧雪球抓取依赖会话，[雪球服务协议](https://xueqiu.com/about/terms)对未经授权的抓取和缓存有限制，当前不启用。
- **宏观**：[世界银行 WDI 中国 GDP 增长率](https://data.worldbank.org/indicator/NY.GDP.MKTP.KD.ZG?locations=CN)是无需 Key 的年度参考，H 本次容器直连超时，未纳入默认。即使连通也应单独标年频、修订和系列许可，不拿它作个股行情。

## 桌面数据与设置

「数据与设置」管理同花顺行情 Key 和 OKX 公开行情开关。OKX 私有账户在「账户连接 → OKX」录入，可选加密保存或仅本次服务。已加密保存的账户启用每 5 分钟只读刷新；交易余额读取先校验返回的权限，缺 Read 时不会继续查询；识别到的认证失败原因只显示本地分类，不透传原始响应。

密钥不回显、不进入浏览器存储、Git 或运行日志，不以明文落库。加密保存的凭据通过[本机凭据库](credential-vault.md)持久化；浏览器刷新不清除进程配置，重启服务清除临时录入。部署来源继续使用独立的外部只读文件。重置回到启动配置，不改外部文件。桌面入口面向当前电脑的可信本机用户，不是 SaaS 密钥管理器。

## 本机启动

将现有、仅含 `HITHINK_FINANCE_API_KEY=...` 的私有文件作为单项 Compose secret 原位只读挂载。不挂载其它旧项目目录、密钥库或开户配置，不把值写进 Compose、Git、浏览器或运行日志。PowerShell：

```powershell
$env:BP_HITHINK_HOST_KEY_FILE = 'D:\path-outside-git\.env.local'
$env:BP_ENABLE_OKX_PUBLIC = '1'
docker compose -f docker/compose.yaml -f docker/compose.live.yaml up -d --build --wait
```

原生 Python 可用 `BP_HITHINK_KEY_FILE` 指向同一私有文件。OKX 公开数据开关代表有权在当前环境查询，不授权账号使用或公开再分发。平台拒绝时停止，不绕过。

## 存储层

| 内容 | 现在和下一步 |
| --- | --- |
| 本机工作界面 | 浏览器保存自选、布局偏好和用户研究笔记。清除浏览器数据会移除浏览器侧信息。 |
| 研究事务与证据 | 历史版本写入的任务、冻结报告和导入仍保留在原 SQLite；当前桌面不读取这些历史开发资料。容器使用 `research` 卷，与普通 JSONL 日志分开。 |
| 真实供应商行情 | 按需明细保留原短缓存；自选公开报价由单服务调度器限速取得并保留每标的最近成功值，默认仅进程内缓存。确认供应商市场数据留存许可且设置 `BP_LIVE_MARKET_RETENTION_APPROVED=1` 后，按需查询可写独立 `market.sqlite3`（最多 250 批），自选最新价仅以最小字段另写 `watch_quotes.sqlite3`，不保存后台原始响应；许可关闭不恢复历史缓存。均不作为长期版本库或授权证明。 |
| 用户账户 | 回显最小余额，本机内存短时处理；和行情、日志、公开包都不混用。 |

后续大量历史分析借鉴 [同花顺 MarketDB](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/python/toolkit/marketdb/README.md) 的 DuckDB 本地分析及增量加载、[Qlib PIT](https://qlib.readthedocs.io/en/stable/advanced/PIT.html) 的时点版本和 [LEAN 的数据格式](https://www.quantconnect.com/docs/v2/lean-engine/data-format/index) 的数据包分层：长期数据按供应商、市场、场所、品种、周期、年/月独立分区；为回放冻结清单与内容摘要，分开成交/收盘、披露、生效、接收等时间，不用接收时间推断历史可用性。不把 OKX 不同场所、现货／永续或 USDT／USD 互相拼接。借鉴 [QuantDinger](https://github.com/OpenByteInc/QuantDinger/blob/main/docs/architecture/PROCESS_ROLES_AND_TASKS.md) 的事务与缓存分离；只有多租户、并发写入和部署场景成立时才迁业务数据到 PostgreSQL，现阶段没有必要先加 Redis、Kafka 或照搬全栈。

许可与技术是两件事：未核实数据转授权前，不做面向客户的再分发。中国大陆商用范围另参照业务合规要求和供应商条款。

如已持有专用 OKX **Read** API Key，交易和提币权限均须关闭。在 Git 目录外用安全位置保存 JSON，仅含 `region`、`api_key`、`api_secret`、`passphrase` 与固定为 `false` 的布尔 `simulated`；桌面拒绝模拟凭据。`region` 取注册地区对应的 `global`、`us-au` 或 `eea`，不能通过换区绕过限制。路径可由 `BP_OKX_READ_KEY_FILE` 提供给原生服务，或以 `BP_OKX_READ_HOST_KEY_FILE` 配合 `-f docker/compose.okx-read.yaml` 注入 Docker。不要把真实 Key 发到聊天、提交 Git、复制旧交易保险库或写进 CLI 参数。路径未配置时不会调用私有 API。

SaaS 付费版的独立数据库、缓存、对象存储和租户验收标准见 [SaaS 基础设施基线](saas-infra.md)。

官方主备顺位、允许的失效降级和授权边界见[数据源顺位与降级](provider-order.md)。
