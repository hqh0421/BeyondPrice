# 真实数据与数据存储

观察清单、标的档案、行情与 AI 投研页仅使用已接入的官方数据。A 股填写真正的交易所代码，BTC 明确选 OKX BTC/USDT 现货，不把旧演示标的自动映射成真实标的。账户查询放在「账户连接」页。接口不可用、未经授权、数据偏旧或缺口均独立呈现，不回落到样例也不冒充已连接。默认 Compose 不读取配置、不向外请求；本地仅 127.0.0.1，无多用户身份认证，不得对公网开放。

- 同花顺：官方扶摇行情 Key 只用于请求同花顺域名的 A 股报价／不复权日线。批次时间与标的时间分开；日线只显示当前上海日期之前的记录。不等于 A 股券商资金、持仓或订单授权。
- OKX 公开：仅 BTC/USDT 同场所现货已确认小时线，区分收线时间和取得时间，不自动获得外部可用时间。默认关闭，显式启用后只向批准的官方域名查询，不自动换地域地址、代理或数据商。
- OKX 账户：独立权限。只有专用只读凭据并通过供应商权限核验后，才允许读 BTC/USDT 交易账户的余额信息。代码没有交易、转账或提现入口。账户余额不会写入任何行情表、SQLite、浏览器持久存储或运行日志。
- A 股券商持仓：未接入。不能用数据服务 Key 推断持仓，也不从同花顺客户端抓取个人账户信息。

## 行情时效与网络

同花顺提供 A 股[行情快照](https://fuyao.aicubes.cn/docs/quickstart/)，当前按需请求，不是逐笔推送。页面区分批次数据时间和本机接收时间。响应耗时是请求发出到收到结果的时间；批次时间差只是从供应商批次标记到本机收到的时间。当前接口没有个股逐笔时间，不承诺逐笔延迟。盘前无价时不补造，日线也不替代盘中报价。

[OKX 公开市场数据](https://www.okx.com/docs-v5/en/#order-book-trading-market-data)不需要账户密钥。本机后端以标准 TLS 直连，不使用浏览器代理、不自动探测代理；网络能否到达需在实际宿主和容器分别测试。若被服务拒绝，不切换路由、地区或数据商来绕过。1 小时 K 线只显示已收线，不叫实时成交价。

## 桌面数据与设置

打开左下角「数据与设置」，可在当前服务进程临时配置同花顺行情 Key、OKX 的专用只读凭据，或开关 OKX 公开行情。录入只校验配置格式，不会自动读取账户。要验证余额，到「账户连接」在 OKX 账户概览主动点「读取只读余额」，权限不符时不会继续查询。

密钥不回显、不进入浏览器存储、数据库、Git 或运行日志。浏览器刷新不清除已有的进程配置，重启本机服务即清除临时录入；需要长久保存时继续使用下一节的外部只读文件挂载。重置回到启动配置，不改外部文件。桌面入口面向当前电脑的可信本机用户，不是 SaaS 密钥管理器。

## 本机启动

将现有、仅含 `HITHINK_FINANCE_API_KEY=...` 的私有文件作为单项 Compose secret 原位只读挂载。不挂载其它旧项目目录、密钥库或开户配置，不把值写进 Compose、Git、浏览器或运行日志。PowerShell：

```powershell
$env:BP_HITHINK_HOST_KEY_FILE = 'D:\path-outside-git\.env.local'
$env:BP_ENABLE_OKX_PUBLIC = '1'
docker compose -f compose.yaml -f compose.live.yaml up -d --build --wait
```

原生 Python 可用 `BP_HITHINK_KEY_FILE` 指向同一私有文件。OKX 公开数据开关代表有权在当前环境查询，不授权账号使用或公开再分发。平台拒绝时停止，不绕过。

## 存储层

| 内容 | 现在和下一步 |
| --- | --- |
| 本机工作界面 | 浏览器保存自选、布局偏好和用户研究笔记。清除浏览器数据会移除浏览器侧信息。 |
| 研究事务与证据 | 历史版本写入的任务、冻结报告和导入仍保留在原 SQLite；当前桌面不读取这些历史开发资料。容器使用 `research` 卷，与普通 JSONL 日志分开。 |
| 真实供应商行情 | 默认按需查询、进程内短缓存。只有确认市场数据留存许可后才可设置 `BP_LIVE_MARKET_RETENTION_APPROVED=1`，写独立 `market.sqlite3` 作为最多 250 批的技术暂存，按来源、范围、取数时间索引；不作为长期版本库或授权证明。 |
| 用户账户 | 回显最小余额，本机内存短时处理；和行情、日志、公开包都不混用。 |

后续大量历史分析借鉴 [同花顺 MarketDB](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/python/toolkit/marketdb/README.md) 的 DuckDB 本地分析及增量加载、[Qlib PIT](https://qlib.readthedocs.io/en/stable/advanced/PIT.html) 的时点版本和 [LEAN 的数据格式](https://www.quantconnect.com/docs/v2/lean-engine/data-format/index) 的数据包分层：长期数据按供应商、市场、场所、品种、周期、年/月独立分区；为回放冻结清单与内容摘要，分开成交/收盘、披露、生效、接收等时间，不用接收时间推断历史可用性。不把 OKX 不同场所、现货／永续或 USDT／USD 互相拼接。借鉴 [QuantDinger](https://github.com/OpenByteInc/QuantDinger/blob/main/docs/architecture/PROCESS_ROLES_AND_TASKS.md) 的事务与缓存分离；只有多租户、并发写入和部署场景成立时才迁业务数据到 PostgreSQL，现阶段没有必要先加 Redis、Kafka 或照搬全栈。

许可与技术是两件事：未核实数据转授权前，不做面向客户的再分发。中国大陆商用范围另参照业务合规要求和供应商条款。

如已持有专用 OKX **Read** API Key，交易和提币权限均须关闭。在 Git 目录外用安全位置保存 JSON，仅含 `region`、`api_key`、`api_secret`、`passphrase` 与固定为 `false` 的布尔 `simulated`；桌面拒绝模拟凭据。`region` 取注册地区对应的 `global`、`us-au` 或 `eea`，不能通过换区绕过限制。路径可由 `BP_OKX_READ_KEY_FILE` 提供给原生服务，或以 `BP_OKX_READ_HOST_KEY_FILE` 配合 `-f compose.okx-read.yaml` 注入 Docker。不要把真实 Key 发到聊天、提交 Git、复制旧交易保险库或写进 CLI 参数。路径未配置时不会调用私有 API。

SaaS 付费版的独立数据库、缓存、对象存储和租户验收标准见 [SaaS 基础设施基线](saas-infra.md)。

官方主备顺位、允许的失效降级和授权边界见[数据源顺位与降级](provider-order.md)。
