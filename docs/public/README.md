# BeyondPrice 本机运行与验收

独立深度研报候选：[功能边界、数据源配置和验收口径](research-studio.md)。原有投研对话继续保留。

**没有生产鉴权，只供本机单人使用。** 同源前端与 API 只接受对应端口的 localhost 或 127.0.0.1，拒绝跨站请求。不要反代到公网或挂入共享容器网络。

- Docker Desktop（Linux 容器）或 Docker Engine：`docker compose -f docker/compose.yaml up -d --build --wait`，默认打开 http://127.0.0.1:8765。基础镜像用固定摘要，首次不在缓存时需要下载。支持 `--wait` 的 Compose 可通过 `docker compose -f docker/compose.yaml ps` 检查健康状态。
- 原生 Python 3.11+：Windows 运行 `.\scripts\run-local.ps1`，其余平台设置 `PYTHONPATH=app` 再运行 `python -m beyondprice.server`。可用 `-Port 18765` 或原生服务的 `--port 18765` 更换端口。
- Docker 使用回环端口、项目专属网桥、非 root 用户和只读容器文件系统。默认不连接上游；[配置可信数据源](live-sources.md)后才按需查询。设置 `BP_PORT` 更换 Docker 端口时，容器与宿主端口须一致。
- `docker compose -f docker/compose.yaml down` 保留命名卷，不要用 `down -v` 清除资料。容器保留原数据卷，原生版默认写 `.local`，两边独立。普通本机日志另存，见[按模块和日期查看日志](operational-logs.md)。

运行 `python docker/verify-docker.py` 可用临时端口和专用卷验收：检查真正的网页入口和静态白名单、无模拟接口、供应商未配置时明确报错、模拟账户被拒绝、临时 Key 重启消失及日志脱敏。不会操作日常使用的卷或真正账户。应用健康检查不证明任何供应商在线。

本机桌面提供健康状态、同源工作区、公开行情与授权只读账户、模型配置与投研、历史会话/复盘及受控 [IM 通知](im-notifications.md)。具体接口与安全边界以本分支代码和当前专题为准；不开放旧纸面模拟或演示数据。开发回归的合成夹具和旧 SQLite 记录不等于真实数据。现行功能及缺项见[现行上下文入口](CURRENT_CONTEXT.md)。

投研覆盖、分层与权限约束见 [双市场投研数据](research-data.md)。

Docker 的可选配置和运行维护统一见[部署手册](docker-deployment.md)。

磁盘预算和运行开销见[部署资源与实测](deployment-resources.md)。
