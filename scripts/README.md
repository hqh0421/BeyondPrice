# 本地脚本

在仓库根目录执行 `.\scripts\run-local.ps1`，打开 http://127.0.0.1:8765。可选 `-Port`、`-Database`、`-LogDirectory` 和 `-NoOperationalLogs` 参数。本机运行数据写入 .local 或调用者显式选择的位置。未提供真实账户或交易配置。

在本机 Docker 上执行 `python docker/verify-docker.py` 可从宿主端口复验并替换一次测试容器。使用随机 Compose 项目和专用临时卷，测试结束自动清理，不读取原生数据库；详见[本地试用](../docs/public/README.md)。

同花顺授权与报表隔离离线回归：`python scripts/verify-ledger-isolation.py`，需要本机 Python 和支持 AES-GCM 的 OpenSSL 3，不需要 Docker、账本凭据或模型。仅使用本机回环与模拟供应商。

自选报价缓存专项：`python scripts/verify-watch-quotes.py`。合成时钟、供应商和实际回环 HTTP，覆盖轮转、限流、时段、删除、停用、默认不落盘、批准留存重启和关闭留存门禁；不请求真实行情、账户、模型或发消息。

市场概览共享缓存专项：`python scripts/verify-market-overview-cache.py`；固定范围租约、GET纯读、共享生产者/BTC、代际与失败留存、宏观日期及无额外落盘的合成回归。


研报合成验收：`python scripts/verify-sec-live-agent.py` 默认离线，两个合成发行人、三种 SEC 投影及幂等重放；仅在明确授权真实 SEC 和配置 `BP_SEC_USER_AGENT` 时显式使用 `--live`，模型始终 Mock。`python scripts/verify-research-studio-ui.py` 用真实本地 HTTP + 隔离 Edge（需 Node Playwright），检查原 AI 投研、旧路由跳转、双尺寸、流式合成、预览与 Word。`python docker/verify-docker.py --image sha256:<本机镜像ID>` 复用已验证的本地构建，独立空白卷、不会拉取镜像或接触真实 SEC；在测试结束时回收专属资源。


三档Agent验收（Python环境需已安装锁定SDK0.4.0.dev8）：`python scripts/verify-financial-agent.py`；`python scripts/verify-sec-live-agent.py --fixture --agent-mode fast|standard|deep`（分别执行，深研失败覆盖可另加 `--missing-quarter`，只允许 fixture）；`python scripts/verify-financial-agent-ui.py` 真实Edge自动/手动双尺寸。运行全套之前默认清空付费模型配置，仅使用临时库和Mock。

本机 CLI 模型后端离线验收：`python scripts/verify-local-cli-models.py`。使用临时目录中的合成假 `codex`/`agy`/`codebuddy` 脚本，验证默认关闭、容器强制拒绝、白名单路径校验、`BP_*` 密钥环境剥离、流式/非流式解析、超时终止不重放，以及与 `qianzhi-harness 0.4.0.dev8`（`run_deep` 及 `ChatModelBase`/`ModelDispatchHooks`）的端到端衔接；不调用真实 CLI、真实账户或外网。
