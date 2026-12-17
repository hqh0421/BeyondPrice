# 行情与披露适配契约：仅供离线合成验收

本阶段提供可复用的**纯函数**，尚未接入工作台、HTTP 服务、worker 或 Docker 镜像。没有行情请求、密钥、账户、真实响应样本、缓存或下单。工作台继续使用原有固定合成数据；本阶段不是数据源切换。

| 契约 | 首批范围与限制 |
| --- | --- |
| 同花顺 A 股 | [官方单只历史 K 线](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/docs/api/a-share/prices.md#历史-k-线)。单只沪深股票完整代码，`1d`、显式 `adjust=none`。交易日期按上海当地日期解释，接口窗口映射为内部半开日期区间。同日、未来或窗口外的行不进入结果。成交量为股、成交额为 CNY；批次时间不能赋给单行。单只响应无标的、周期和复权回显，因此必须绑定正确的请求上下文。未核验交易日历、停牌、收盘最终性或复权因子历史。 |
| OKX BTC | [官方市场历史 K 线](https://app.okx.com/docs-v5/en/#order-book-trading-market-data-get-candlesticks-history)。只支持 OKX 的 `BTC-USDT` 现货 `1H`，不读其他市场或永续。开盘时间为毫秒，成交量为 BTC，成交额为 USDT。只接受确认且在窗口及截止时点内的闭合 K 线。不做分页、补缺或重试；空或非空结果都不承诺完整覆盖。 |
| A 股披露 | [上交所公告](https://www.sse.com.cn/disclosure/listedinfo/announcement/) / [巨潮资讯](https://www.cninfo.com.cn/new/index) 是独立的披露入口。[同花顺公开服务说明](https://github.com/Hithink-Tech-Org/Financial-API/blob/main/README.md)区分公告索引或解读和公告原文。这里只处理合成元数据字段，用保留的 `.invalid` 域，日期不能伪装成精确发布时间，更正保留独立版本及被替代版本引用。没有下载或解析公告原文。 |

开发者可从源码显式导入 `beyondprice.data.source_normalize`；三个入口都要求 `fixture_only=True`，输出始终标记 `synthetic=True`，`effective_available_at` 始终为空。接口非成功响应不作空行情成功处理，重复行折叠，同键冲突报错。使用宿主侧 JSON 解码时，通过 `json.loads(..., parse_float=Decimal)` 保留精度；不要将二进制浮点值作为经济数值传入。现有合成报告、快照和回放契约不变。

**真实数据仍未放行。** 先核验具体组织或账号、数据集、地区、用途、留存、界面展示、导出和再分发范围，再采用独立凭证引用（OKX 公共行情不需要交易账户密钥）。旧 key 或历史连通结果不等于允许本应用使用。公共接口与行情授权也不同，参见 [OKX API 条款示例](https://www.okx.com/en-ae/help/okx-api-agreement)；以实际接入主体和地区适用的协议为准。真实接入还需单独验收关窗和版本可见时间、分页和覆盖率、限频、租户隔离、授权及撤权。未通过时不进入正式研究、缓存、回放或导出。
