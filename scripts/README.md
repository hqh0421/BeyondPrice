# 本地脚本

在仓库根目录执行 `.\scripts\run-local.ps1`，打开 http://127.0.0.1:8765。可选 `-Port`、`-Database`、`-LogDirectory` 和 `-NoOperationalLogs` 参数。本机运行数据写入 .local 或调用者显式选择的位置。未提供真实账户或交易配置。

在本机 Docker 上执行 `python scripts/verify-docker.py` 可从宿主端口复验并替换一次测试容器。使用随机 Compose 项目和专用临时卷，测试结束自动清理，不读取原生数据库；详见[本地试用](../docs/public/README.md)。
