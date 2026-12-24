# 本地脚本

在仓库根目录执行 `.\scripts\run-local.ps1`，打开 http://127.0.0.1:8765。可选 `-Port`、`-Database`、`-LogDirectory` 和 `-NoOperationalLogs` 参数。本机运行数据写入 .local 或调用者显式选择的位置。未提供真实账户或交易配置。

在本机 Docker 上执行 `python docker/verify-docker.py` 可从宿主端口复验并替换一次测试容器。使用随机 Compose 项目和专用临时卷，测试结束自动清理，不读取原生数据库；详见[本地试用](../docs/public/README.md)。

同花顺授权与报表隔离离线回归：`python scripts/verify-ledger-isolation.py`，需要本机 Python 和支持 AES-GCM 的 OpenSSL 3，不需要 Docker、账本凭据或模型。仅使用本机回环与模拟供应商。
