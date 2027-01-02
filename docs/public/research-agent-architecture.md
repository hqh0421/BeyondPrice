# 金融研究 Agent：固定研究骨架与有界 ReAct

更新：2026-12-26。第一版已实现并在本机运行 `c4a753f`；原标准流程作为基线保留。自动意图默认开启，手动快问、标准投研、深研可覆盖，自动深研先确认。真实模型效果仍待用户验证。

## 参考项目与证据

此前对标已覆盖数据与量化基础设施，本轮只补齐投研 Agent 编排的差异；不把产品营销等同于源码实现，不以 Star 数证明准确性。

| 对标 | 可核验模式 | 适合复用的原则 |
| --- | --- | --- |
| [QuantDinger Copilot](https://quantdinger.com/doc/architecture/COPILOT_RESEARCH.html) / [Research Pipeline](https://www.quantdinger.com/doc/architecture/AI_RESEARCH_PIPELINE.html) | 研究任务的 ConversationGraph 按工具结果选择下一步，统一轮次与额度、检查点；研究管线有固定资产数据与就绪门槛 | 混合有界循环、固定证据要求、任务恢复；不把所有查询变成长任务 |
| [TradingAgents](https://github.com/TauricResearch/TradingAgents) / [使用说明](https://github.com/TauricResearch/TradingAgents/blob/main/docs/usage.md) | 主 Agent 编排权益、宏观、量化、风险专业研究，预设研究技能；旧[论文](https://arxiv.org/abs/2412.20138)的多角色辩论不能代替最新实现说明 | 先分工后汇总，专业技能按需调用，不默认启动多 Agent 全家桶 |
| [FinRobot](https://ai4finance-foundation.github.io/FinRobot/) | Lead、Data、Analysis、Modeling、Synthesis、Report 专业管线与多角色研究；财务计算由代码执行 | 固定数学与会计规则，模型负责分析表述 |
| [OpenBB Workspace](https://docs.openbb.co/workspace/developers/ai-features/mcp-tools) / [AI SDK](https://docs.openbb.co/workspace/developers/openbb-ai-sdk) | 官方支持 MCP 工具、选择与执行、结果回传 | 标准化适配、工具级授权与证据契约；不推断其商业内核完全使用 ReAct |
| [AlphaSense Generative Search](https://help.alpha-sense.com/hc/en-us/articles/41666587181203-Interacting-with-Generative-Search) / [Workflow Agents](https://help.alpha-sense.com/hc/en-us/articles/43235900768915-AlphaSense-Workflow-Agents) | 快速问答、复杂研究拆分并汇总、可复用工作流；内部实现未完整公开 | 按任务复杂度分级，生成与企业工作流分开 |
| [FactSet AI for Banking](https://www.factset.com/product-blog/overviews/when-a-market-signal-lands-heres-what-factset-ai-for-banking-does) | 市场信号触发预设研究模板、数据回链、人工审核 | 高风险对外报告保留审阅与证据 |
| [Microsoft RD-Agent](https://github.com/microsoft/RD-Agent/blob/main/docs/scens/data_copilot_fin.rst) / [Qlib PIT](https://qlib.readthedocs.io/en/latest/advanced/PIT.html) | 假设→因子实现→回测→反馈迭代；PIT 防止未来信息泄漏 | 因子研发是独立实验闭环，不能直接混入普通研报；时点规则为确定性底座 |

已在 [研究数据](research-data.md)、[数据源](live-sources.md) 和 [研究路线](research-roadmap.md) 沉淀的 MarketDB、OpenBB 标准化、LEAN、Freqtrade、Qlib 等属于数据/回测基础设施；继续借鉴，不当作 Agent 编排同类。通用架构亦参考 [Anthropic Building effective agents](https://www.anthropic.com/research/building-effective-agents)：先以简单可测机制建立基线，必要时引入复杂度。

## 第一版设计与后续边界

- 快问：已确定标的及单个事实意图直接读授权来源缓存，零额外规划。
- 标准投研：沿用单次模型规划、有界工具选择、固定结果完整性检查与综合生成。每次最多 5 个有权限的工具。
- 深度研报：先识别标的、时间范围、具体目标以及应有证据；获取数据后运行确定性检查，遇到关键缺口或矛盾才排入下一轮有界 ReAct。首版不突破现有总 5 工具上限，最多 3 次规划（含首轮），不是每轮 5 个。以后扩大至 8/10 须另设显式评估和预算。
- 每轮共享累计模型调用、Token/金额、工具、时间预算，保留步骤、证据来源、失败及未取得项；重启/取消/重放语义明确。不能用模型生成的自然语言替代会计公式或金额计算。
- SEC 年报、季报、公告三个工具共享发行人数据批次；按来源/标的/披露版本/统计期间缓存去重。单季、财年累计、时点余额区分；不对未披露现金流猜数或跨币种拼接，不把披露索引当公告正文。引用必须落回证据快照。
- 目前同一所选模型用于规划及最终综合，模型分级留后续。通用证据检查循环继续直接复用独立千智 Harness `0.4.0.dev8`、Git `1579d685a3522c65a0654d6c50017146ffb3324e` 的 `run_verify_refine`；金融域规则与证据契约留价格之外。遵循明鉴的独立效果与安全验收边界。

## 验收设计

先用相同模型、冻结公开数据快照比较现有单次规划基线及混合流程，至少 20 条合成/准真实问题：AAPL/MSFT 年度、单季/累计现金流、不同财年、重述 10-K、公告与突发事件、同业、A 股披露、BTC 现货/永续边界。覆盖缺失源、矛盾证据、超时、错误工具 ID、重复重放、取消与服务重启。

硬门槛：用到的数字与确定性计算一致、引用可回链、权限和时间点正确、无未授权请求/未来信息泄漏、无额外付费重试、预算不可超限。比较证据覆盖及正确率、人工复核时间、工具与模型实际次数、Token/金额中位及 P95、耗时中位及 P95；没有可证明净增益不默认开启。没有付费模型验收授权时仅 Mock，禁止实际交易。

## 已实现与验收事实

- 前端自动先走不计费的确定性意图路由，再按任务调用模型；单事实快问直接取数，标准一次模型规划（或单源直接取数），深研仅在证据不足或冲突时重新规划。手动覆盖独立于语义标的识别。
- 25 个实际工具定义；每次深研最多 3 轮、5 个不同的逻辑数据工具、最多 3 次规划与 1 次综合。三个 SEC 投影共享发行人批次；不得重复取同一工具。深研总输入保守预估 65536 单位（不是精确计费 Token），输出请求上限合计 10496 Token。可选配置费率下，模型版本绑定的累计金额预留在派发前检查；无可信费率时不声称有金额硬上限，用户确认后方可调用。
- 复用 SDK 的真实 Verify&Refine，而不接管产品的安全网络适配、凭据、模型账本和金融确定性计算。工具调用与模型派发前记录进度，结果及证据保存在 SQLite；崩溃后可只读查询最后已保存状态，不自动重放可能计费请求。未实现无限 ReAct、原生模型 tool_calls、跨进程自动补跑或分布式多Agent。
- 以下为此前 Harness 0.2.0 的历史验收记录，并非 0.4.0.dev2 或 dev6 的镜像验收：188 项 Python 定向和回归（164 历史回归 + 24 新增）、35 JS/CJS 语法、76 精度与对话定位通过；实际 Edge 1440 中文/390 英文 8 轮（含自动快问、自动深研），原研报预览 Word 列也通过。真实 Linux SDK 镜像使用固定源与12个依赖轮包、逐哈希校验，隔离 Docker 苹果/微软各两轮规划、3工具、重放与进度回查、HTTP及重建持久化通过。真实用户模型没有调用，尚未证明研报质量增益。

此前 0.2.0 的运行版 `c4a753fa43644d57e35525004b46d712d81c6fa2`、镜像 `sha256:efe69d646ce336dcb93cadbbee846eab99ca15784d5c6eff8ffc9b7126844404`，当时本机8765健康，原数据/日志卷、SEC配置保留。此记录不代表当前部署状态。

- 0.4.0.dev2 历史候选升级验收：CPython 3.12 独立 wheel 安装、固定 Git 源 35 个 Python 文件逐字节核对、26 项金融 Agent 回归，以及两发行人 × 快问/标准/深研的合成 HTTP 端到端验收均通过。深研实际调用安装包中的 Verify&Refine、每次两轮规划与三项证据工具、重放不重复派发；未调用付费模型或真实数据源。仍须重新构建并扫描实际部署镜像、验证真实网关及研报质量；MCP/A2A/PostgreSQL 可选扩展未启用。

- 0.4.0.dev6 候选固定 SDK Git `aa47e6a1b9b9a762c353b094f278d7f48db088ac`。完整的必要证据且无矛盾才返回 `verification_ok=true`、`verification_termination=verified`；证据缺口无法补齐或预算耗尽时，SDK 的真实结果为 `false/stopped`，保留原证据和停止原因，只允许在证据边界内综合，绝不把停止当成已验证。跟踪、在途检查点、最终模型输入和结果元数据保持一致；这仅是取证覆盖核验，不等于研报结论通过事实审核。
- CPython 3.12 Windows 独立安装实际 dev6 wheel 用现有兼容依赖通过 101 项离线回归（金融 Agent 29 项）；AAPL/MSFT × 快问、标准、深研完整、深研缺季度共 8 个真实本机 HTTP/SSE 合成场景通过，原请求回放不产生额外模型或取证请求。缺季度两例均保留年度与公告资料，季度事实为零，SDK 结果为 `false/stopped/unresolved_required_evidence`。Linux amd64 glibc 和 musl 各 13 个已锁定依赖 wheel 逐哈希及 SDK 38 个 Python 源文件、声明、RECORD、许可证核验通过；未运行 Linux 镜像、漏洞扫描、真实网关/模型或真实市场数据，对研报效果和生产上线仍不得作保证。

- 2027-01-01 dev8 兼容候选使用正式 PyPI wheel `cb2fa626ac26a56c1d9a8b285d0c1d1b4b0fb1fc19c140d21d3a9ba79e108acb`，仍保留未解决证据时 false/stopped 的语义；部署镜像与真实模型效果须独立验收。 Windows CPython 3.12.12 使用正式 wheel 与锁定依赖通过 89 项离线回归（含 29 项金融 Agent）及 AAPL/MSFT × 快问、标准、完整深研、缺季度深研共 8 个真实本地 HTTP/SSE 合成场景。缺季度两例仍明确 false/stopped，重放无额外模型或取证派发。Linux amd64 glibc 和 musl 各 13 个依赖 wheel 及 SDK 38 个源文件、许可证、RECORD 逐哈希核验；同名篡改 wheel 拒绝。未构建或扫描实际 Docker 镜像、未调用真实模型或市场数据。

- 2027-01-02 回流 `main` 复验（Linux CPython 3.12.16）：复验 glibc/musl 双平台 13 个锁定依赖 wheel 与 `qianzhi-harness==0.4.0.dev8` 38 个源文件逐哈希一致；隔离 venv 通过 19 组 209 项离线 Python 回归（含金融 Agent 29 项）与 AAPL/MSFT × 4 模式共 8 个合成 HTTP/SSE 场景（深研与缺季度深研均验证真实安装 SDK 精确调用 2 次且重放无额外调用），44 个 JS/CJS 语法与 76 项精度/7 项衍生品缓存纯 Node 断言全部通过。同步修复 `docker/Dockerfile`、`docker/Dockerfile.dockerignore`、`docker/verify-docker.py` 漏打 `derivatives_cache.py` 与 `derivative-cache.js` 的问题，并完成剥离 `pip`/`ensurepip` 的只读容器 `--network none` 冒烟（`/api/v1/ready`、`capabilities.deep=true`、`/workbench/derivative-cache.js`、`entrypoint.py check` 均通过，临时镜像已回收）。未验收边界：未运行 Playwright/Edge 浏览器回归、未在宿主机桥接网络下运行 `docker/verify-docker.py` 完整 Compose 重建（当前 Linux 沙箱内核无 `br_netfilter`）、未做镜像漏洞扫描，未调用真实模型、真实行情/账户或生产部署。
