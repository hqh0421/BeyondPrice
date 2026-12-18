# 双市场投研数据与证据边界

BeyondPrice 本机版按研究问题取数，不按供应商把任意口径混到一起。状态必须区分：**界面已接入、本机只读已实测、目录有但未验证、商业用途待授权、当前不可用**。公开接口、已有 Key、开源许可证并不是商业缓存、再分发或提交外部模型的许可。

| 场景 | 本机数据与边界 | 仍需补齐 |
| --- | --- | --- |
| A 股公司经营 | 同花顺官方年度、季度合并三表；保留币种、报告期、披露日期和取数时间。资产负债是期末数，季度利润/现金流不假定累计或单季。缺失不记零。 | 公告原文及更正版本、口径核验后再做同比和派生单季、分红除权、行业估值对照 |
| A 股从公告到异动 | 同花顺公告索引、个股分时新闻首批、龙虎榜最新可用日；龙虎榜仅当前标的，不泄露市场整榜，不以席位代表完整资金或实际持仓。 | 回链巨潮及两所公告、公告时间与行情窗口对齐；股东进出、解禁、业绩预告、指数成分历史 |
| A 股行情 | 同花顺报价与不复权日线、本机 BaoStock 同股同口径档案；银河单标只读热备试点，不常驻、不升主源。 | 更长历史、有授权的跨时段验证、真实交易时点可用性、来源明确的估值和因子 |
| A 股主力资金 | 暂不接同花顺端内专用接口；旧项目的东财字段不同，不拿它假装同一资金口径。 | 找到有商业授权、公开计算口径的来源后，以估算标签做独立观察；不推断真实机构账户或涨跌因果 |
| BTC 市场结构 | OKX BTC/USDT 现货已闭合小时 K 线；独立的 BTC-USDT-SWAP 资金费率和 OI，区分预测/已结算、张/BTC/USD、源时刻/接收时刻；单项缺失不影响另一项。 | 现货成交/盘口、期货期限结构、交易所间对照；不能用其他市场填空。API 免 Key 也不等于数据可商用。 |
| BTC 宏观和链上 | 尚未进本机研究入口；不把旧采集值无条件接入。 | 先从官方宏观序列及其修订、可验证链上指标入手；ETF资金按发行人出处、币种和业务日核对，不把二手估算当交易所流水。 |

实现原则借鉴 [QuantDinger 的股票池与基本面边界](https://github.com/OpenByteInc/QuantDinger/blob/main/docs/trading/PUBLIC_UNIVERSE_AND_FUNDAMENTALS_CN.md)、[Qlib 历史时点数据](https://qlib.readthedocs.io/en/latest/advanced/PIT.html)、[OpenBB 标准化](https://docs.openbb.co/odp/python/developer/standardization)及 [Freqtrade 数据下载](https://www.freqtrade.io/en/stable/data-download/)。公开资料：[同花顺财报](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/docs/api/a-share/financials.md)、[公司行动](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/docs/api/a-share/corporate-actions-adjustment-factors.md)（接口名不等于返回因子）、[资讯域](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/docs/api/news/README.md)、[OKX API](https://www.okx.com/docs-v5/en/)、[OKX 数据使用协议](https://www.okx.com/zh-hans/help/okx-api-agreement)。不分发任何真实行情、财务或新闻样本。

## 验收问法

- 「利润是否转化成现金？」同币种、同报告口径，并能追到披露日期及原文；口径未核验只描述原字段，不下同比结论。
- 「这次上涨发生了什么？」把公告事实、媒体报道、龙虎榜披露分栏；只说明发生与顺序，不凭时间相邻断定因果。
- 「BTC 持仓增加是多头加仓吗？」不能从 OI 单独推断买卖方向；预测资金费率不能当作结算实际。
- 「缺没缺数据？」源无记录/没授权/校验失败/过期须区分；缓存不能证实新数据，历史测试不能用之后发布或修订的数据。

## 公告版本试点

在 AI 投研或标的档案选择 `301607.SZ`，打开「公告原文与更正」。首期只覆盖经人工核对的富特科技 2025 年报，不代表全市场；按北京时间完整自然日查询，不猜盘中公告时刻。用 2026-04-26、2026-04-28 和 2026-05-08 可依次看到尚未披露、首报、更正版。仅返回巨潮原文与更正链接，不下载或存储 PDF，不提供投资结论。返回的定位摘要只校验定位元数据，不是 PDF 内容哈希，也还未接进持久化研究回执。
