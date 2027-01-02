# BeyondPrice 现行上下文（唯一开发入口）

更新：2027-01-02。现行产品源码基线为公开 GitHub `main` 的 `409d8329d4c760eb35a28ba4ce0ab6f5cbf76048`。本文用于当前开发，不代表某台设备运行的版本或生产上线。以该基线源码、下列当前专题与同版本实测为准；后续有代码变更时同步更新对应专题与本入口。

## 当前交付范围

- BeyondPrice（价格之外）为本机单用户、只读金融投研工作台，覆盖 A 股、BTC、公开行情与宏观观察、证据投研、会话与复盘、授权账户只读查看及可选离线语音。没有生产级鉴权，不应直接暴露到公网。
- 市场与账户展示以授权范围内的本地快照为先；保留来源、观察时点及陈旧状态。页面自动读取已有结果不等于授权新的外部请求，不触发模型、交易或消息外发。同花顺投资账本与 OKX 私有账户按明确授权读取；不得跨账户或跨币种虚构汇总。
- 显式模型配置与确认、预算和工具权限仍由产品控制；金融域证据与确定性计算留在 BeyondPrice。SDK 复用不改变用户授权、数据契约或财务计算规则。研究引用有据可查，不等于模型结论已通过事实审核，也不是个性化投资建议。
- 当前源码包含 BTC 永续公开观察缓存（仅启用并授权的 OKX_PUBLIC 固定范围、可见标签页短租约、失败退避及同代际快照）；不扩大数据留存或自动外发权限。详见[本地快照与自动刷新职责](local-data-refresh.md)。

## 主线集成与验收

2027-01-02 已将千智 Harness dev8 金融 Agent 兼容及证据中止语义合入主线。固定正式 `qianzhi-harness==0.4.0.dev8`（SDK Git `1579d685a3522c65a0654d6c50017146ffb3324e`，PyPI wheel SHA256 `cb2fa626ac26a56c1d9a8b285d0c1d1b4b0fb1fc19c140d21d3a9ba79e108acb`）。深研复用 SDK Verify&Refine，在有限轮次和累计工具预算内补证；必要证据缺失且不能补齐时明确 `false/stopped`，保留原证据与停止原因，不冒充验证成功，不自动重放可能计费请求。Docker 运行时补齐 `derivatives_cache.py` 与 `derivative-cache.js`。

| 同版本隔离验收 | 已确认结果 |
| --- | --- |
| Linux CPython 3.12 离线 Python | 19 组 209 项通过，含金融 Agent 29 项 |
| 合成 HTTP/SSE | 8 个 SEC 场景通过，深研真实安装 SDK 调用与不重复派发语义核验 |
| 前端静态检查 | 44 个 JS/CJS 语法、76 项精度与 7 项衍生品缓存 Node 断言通过 |
| 供应链一致性核验 | glibc/musl 双平台 13 个依赖 wheel 及 38 个 SDK 源文件逐哈希核验 |
| 容器离线切片 | 剥离 pip 的只读容器 `--network none` 冒烟通过：`/api/v1/ready`、`capabilities.deep=true`、`/workbench/derivative-cache.js`、`entrypoint.py check` |

尚未完成本基线的 Playwright/Edge 浏览器回归、宿主机桥接网络上的完整 Compose 重建（当次 Linux 环境内核缺少 `br_netfilter`）、实际部署镜像漏洞扫描，也未调用真实模型、真实行情/账户或进行生产部署。不能由离线/合成回归推断真实研报效果、供应商连通性或生产交付。详见[金融研究 Agent 架构](research-agent-architecture.md)。

## 独立候选和下一步边界

- Harness dev9 适配位于独立的草稿 [PR #1](https://github.com/hqh0421/BeyondPrice/pull/1) 候选分支 `feature/harness-dev9-evidence-stop-20270102`，未合入当前 main；不能将候选验收写成主线功能或正式发布。独立量化开发分支 `feat/unified-quant-platform` 同样未合入本交付线。
- 优先补齐当前主线浏览器、完整 Docker Compose、实际镜像安全和真实模型/数据源的独立授权验收。以明确可复现的证据作为发布门槛，不将 SDK 版本升级视为金融研究效果已提升。
- 真实账户、付费模型、真实通知及扩大数据留存必须分别获得授权。专业全量回测、实盘策略执行、多租户生产 SaaS 不在当前交付范围。

## 按需读取现行专题

| 主题 | 文档 |
| --- | --- |
| 项目入口、运行验收 | [README](../../README.md)、[中文 README](../../README.zh-CN.md)、[本机运行](README.md)、[贡献指南](../../CONTRIBUTING.md) |
| 部署与维护 | [Docker 部署](docker-deployment.md)、[部署资源](deployment-resources.md)、[运维日志](operational-logs.md) |
| 授权、数据与账户 | [行情与账户](live-sources.md)、[密钥](credential-vault.md)、[投资账本](hithink-ledger.md)、[行情口径](professional-markets.md)、[指数](index-quotes.md)、[来源顺序](provider-order.md)、[来源契约](source-contracts.md) |
| 投研、证据与宏观 | [AI 投研](ai-research.md)、[深度研报工作台](research-studio.md)、[投研数据](research-data.md)、[宏观背景](global-context.md)、[金融研究 Agent 架构](research-agent-architecture.md) |
| 通知与缓存 | [IM 通知和授权](im-notifications.md)、[本地快照与自动刷新职责](local-data-refresh.md) |

仅按任务读取相关专题；专题内带日期、提交或版本的历史验收只证明对应版本，不自动视为当前事实。具体 API、行为、默认值以当前源码与同版本实测为准。其他分支、规划、归档与旧版本不默认注入；旧记录留在 Git 历史中，按需追溯。

每项开发须在同轮变更中修正受影响的专题与入口，标明验收基线、实测证据及未覆盖边界；不复制已过期信息为当前事实。隔离验收使用合成数据和独立资源，不擅自启用付费请求、真实账户或外发；保留 Git 历史，不以删除文档替代已摄入知识的撤回。
