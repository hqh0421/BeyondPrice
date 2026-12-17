# BeyondPrice 0.1.0 本地试用

需 Python 3.11+；运行 `.\scripts\run-local.ps1` 后访问 http://127.0.0.1:8765。服务只监听 127.0.0.1，拒绝不匹配的 Host 和跨站请求。**没有生产鉴权，不适合部署到公网或供多人访问。**

A 股样例：标的 DEMO-CN-EQUITY-A。合成报告在 2026-12-14T01:00:00Z 首次可见，2026-12-18T01:00:00Z 更正；更正生成新快照，旧研究保留当时资料。
BTC 样例：标的 BTC-USDT。合成场所与交易对固定；2026-12-17T07:00:00Z 有缺口，07:05Z 同场所确认后才可作窗口比较。合成报价不代表现实市场价格。建议用资料时点比较几个结果。

| 本机 API | 说明 |
| --- | --- |
| GET /api/v1/health, GET /api/v1/instruments | 服务和合成标的 |
| POST /api/v1/research-runs | JSON instrument_id 和 question，as_of 可选，需 Idempotency-Key |
| GET /api/v1/research-runs/{id}, GET /api/v1/research-runs/{id}/evidence | 作业对应报告与冻结证据 |
| GET /api/v1/jobs/{id}, GET /api/v1/jobs/{id}/events?after=… | 状态和基于游标的进度 |
| POST /api/v1/jobs/{id}/cancel | 停止未完成的本地作业；已完成则保留真实终态 |
| GET /api/v1/snapshots/{id} | 读取固定的合成快照 |

前端与 API 同源，运行数据放 .local，测试不会修改旧金融项目。verified 是合成数据内部能核对，limited 表示有可核事实但资料不全，abstained 是证据或请求不满足条件；都不是预测或投资建议。当前没有真实行情、账户、模型或下单接口。
