# 数据源顺位和降级

首版按数据种类选源，不能用“一个全局顺位”替代市场与口径约束。新源先平行对照，核验授权和交易日／时段，再进入实际备用，不因注册到 Key 就提升权重。

| 数据 | 顺位和已实现范围 | 尚未启用 |
| --- | --- | --- |
| A 股盘中报价 | 同花顺官方单标的报价；短时故障只可能展示同标的旧真实数据并明确标记，盘前空值仍为空 | 需要交易所许可或合规转授权的独立盘中备用；日线、昨收、抓取页面不能代替实时 |
| A 股不复权日线 | 同花顺官方为主；同标的历史结果按时效标记 | Tushare Pro `daily` 仅适合个人桌面影子备用，须有效 Token、权限并比对时点、未复权、成交量/成交额单位、停牌及更正；付费 SaaS 不沿用个人许可证 |
| 交易日历与公告 | [上交所休市公告](https://www.sse.com.cn/disclosure/dealinstruc/closed/list/)、[巨潮披露](https://www.cninfo.com.cn/new/commonUrl?url=disclosure%2Flist%2Fnotice) 等官方原文作为独立事实来源 | 不是 OHLC 或盘中替代接口；接入原文需核验稳定接口、权利、版本和适用时间 |
| OKX BTC/USDT 现货小时线 | 官方近期行情；该入口暂时不可用时尝试同官方域名、同所/品种/周期的 `history-candles`。不会在拒绝、限流、返回数据校验失败时转接口绕行；只接受近期已确认数据，不拼接两个接口的蜡烛；再按规则显示同范围旧数据 | [同所历史归档](https://www.okx.com/historical-data)用于离线候选回填；[Binance 官方数据](https://github.com/binance/binance-public-data)只做独立市场对照，不补 OKX |
| 账户 | OKX 独立只读凭据，无缓存、无跨账号替代。A 股实际持仓须由开户券商授权 | 现有同花顺行情 Key 不是券商持仓权限；账户为空或失效不拿样例账号替代 |

> 软兜底不等于双供应商容灾。旧快照需要保持原时间、来源、周期、复权和币种；原供应商返回权限失败、标的错误或无数据时，不使用旧缓存覆盖问题。SaaS Redis 与对象存储底座另见 [SaaS 基础设施说明](saas-infra.md)。

本机最后一次成功结果保存在有界进程缓存，最多 64 个范围。只在超时、上游暂时不可用或限流时用；A 股快照最多 30 分钟、A 股日线最多 3 天、BTC 最多 4 小时。使用原取数时间，不因重复命中续期，重启进程不保留。源时间不明仍然不明，缓存老化时间不等于交易所发布延迟。不把陈旧结果再写进行情历史。运行日志只保存是否返回、空报价、缺口、历史入口、旧缓存回退或失败等枚举，不记录账号、标的、金额或响应正文。

候选源先做影子验证：记录有效数据率、拒绝/限速、取数延迟、缺 bar、重复、异常更正与盘前空值，再按实际测量排序。商业用途先核对留存、再分发、地区、用户数和显示许可。参考 [Tushare 日线](https://tushare.pro/document/2?doc_id=27)、[Tushare 数据协议](https://tushare.pro/document/1?doc_id=405)、[上证信息](https://www.sseinfo.com/services/assortment/level1/)、[深证信息](https://www.szsi.cn/cpfw/fwsq/hq/index.htm)、[OKX 历史接口](https://www.okx.com/docs-v5/en/#order-book-trading-market-data-get-candlesticks-history)。
