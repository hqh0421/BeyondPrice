# 价格之外 · BeyondPrice

**看生意，不只看价格。** 一个桌面优先的双市场只读投研工作台：用白话提问，点开数字核对证据，也能看到哪里还缺资料。

## 本地运行

从项目根目录选一种方式启动，打开 http://127.0.0.1:8765。仅供本机单人使用，不要发布到公网或共享网络。

**Docker（推荐）**：切到本机 Linux 容器，使用支持 `--wait` 的 Compose。首次缺少基础镜像时需要从镜像仓库下载。

```console
docker compose up -d --build --wait
docker compose ps
```

`docker compose down` 停止服务，研究数据保存在项目专属命名卷。可选 `python scripts/verify-docker.py` 另开临时环境验收，不动日常使用的卷。

**原生 Python 3.11+**：不安装第三方依赖。

```powershell
.\scripts\run-local.ps1
```

其他平台可设置 `PYTHONPATH=app` 后运行 `python -m beyondprice.server`。两种方式的数据库各自独立。在「研究历史」中可重新打开当前数据库保留的最近 30 条已结束研究与原证据。端口、存储和验收见[公开使用与接口说明](docs/public/README.md)。

0.1.0 本地预览仅使用**合成数据**。A 股演示公告在披露前不可见，更正不覆盖原快照；BTC 演示仅用同场所已确认的现货数据，缺一根也不补造。规则结果 verified 只表示在这份合成资料中可以核对，不是真实行情验证。本项目当前没有外部模型、实时行情、真实账户、下单和自动交易；也不提供投资建议。

- app/beyondprice/：数据快照、研究规则、SQLite 作业、运行编排和本地 HTTP。
- app/contracts/：公开合成结构样例。
- frontend/：无构建依赖、同源加载的模块化 Web 界面。
- scripts/：本机启动脚本与 Docker 隔离验收。
- docs/public/：可公开的使用和接口文档，包括[按模块和日期查看本机运行日志](docs/public/operational-logs.md)。

[Apache License 2.0](LICENSE) 适用于本项目可授权的自有代码。品牌标识保留权利；仓内标识用于原样显示本应用，不构成商标授权、背书或重命名许可。市场数据、第三方标识和商业服务的权限另行核验。此发布包含自有实现与合成样例，不含第三方行情或交易记录。
