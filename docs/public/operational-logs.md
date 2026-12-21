# 本机运行日志

## Docker 快速排错

运行 `docker logs --timestamps --tail 100 beyondprice-workspace-1` 查看启动、HTTP 异常（4xx/5xx）、已采集的慢请求（至少 1.5 秒）与后台任务事件。控制台与文件共用脱敏字段，不输出请求正文、原始异常或密钥。正常轮询不会刷屏；分模块 JSONL 仍保存在独立日志卷。Docker 控制台日志每段 5 MB、最多 3 段，非阻塞写入。

运行日志用于查慢请求、异常和任务接续。它不存研究问题、证据、行情、账户或密钥，也不替代 SQLite 中保存的报告、来源与任务事件。

## 到哪里查

| 运行方式 | 日志位置 |
| --- | --- |
| 原生默认 | `.local/logs/operational-v1/<UTC日期>/<模块>.00.jsonl` |
| 原生指定 `-Database` 或 `--db` | 默认是该数据库的同一父目录下 `logs/operational-v1` |
| 原生指定 `-LogDirectory` 或 `--log-dir` | 指定目录下的 `operational-v1`。并行运行多个本机服务时分别指定不同目录；一个目录只支持一个写入进程 |
| Docker | 独立命名卷 `operational_logs`，容器内是 `/var/log/beyondprice/operational-v1`。项目默认名为 beyondprice 时，卷名为 `beyondprice_operational_logs` |

例如 `2026-12-17/http.00.jsonl` 是 HTTP，`2026-12-17/worker.00.jsonl` 是任务。日期是 **UTC 日期**，不是本机时区。Docker 可在仓库根目录用：

```console
docker compose -f docker/compose.yaml exec -T workspace ls -R /var/log/beyondprice/operational-v1
```

还没有发生会记日志的请求时，目录可能还不存在。容器只用非 root 用户写入日志卷，停服务或正常重建容器不删除卷。不要用 `down -v` 排查问题，它会同时移除这个项目的日志卷和研究数据卷。

## 怎么定位

- 在浏览器开发者工具的响应头里找 `X-Request-ID`，也可以用错误提示中的请求编号。在同一天的 `http.*.jsonl` 搜这个号码。
- 如要继续追任务，在提交或报告请求记录里取同一 `run_id`、`job_id`，再查 `worker.*.jsonl`，可关联领取、续接、完成或中断。HTTP 请求号不会作为新敏感字段写入研究数据库；两个模块以原研究/任务编号连接。
- 判断问题时先看路由模板、状态码、错误码和 `duration_ms`。字段只有值确知且安全时才出现；未知编号失败只用请求号定位。HTTP 的成功静态请求、存活检查和 GET 任务状态/事件轮询默认略过；应用处理到的失败仍记一条，不承诺覆盖所有低层协议异常。

每行是单独的 JSON。共有字段：`schema_version`（当前 1）、`timestamp`（ISO 8601，UTC）、`level`、`module`、`event`。HTTP 事件是 `request`；任务事件可有 `claimed`、`reclaimed`、`finished`、`interrupted`、`iteration_failed`。任务记录里的 `attempt` 是原任务的执行尝试次数，而不是发起了另一条研究。

## 保留、隐私与回退

单个模块每天最多 4 个分段（`.00` 至 `.03`），每段最多 1 MiB。只保留当前 UTC 日和之前 6 个 UTC 日，最多 56 个管理分段，常规运行不会累积超过约 56 MiB。写入跨日时，只清理版本目录内过期、名称和首行格式匹配的普通文件。不递归删除，不动未知文件、符号链接、硬链接、旧版本目录或研究数据库。长时间停止没有新写入就不会触发清理。

日志后台队列最多 512 条，队列满、分段限额、路径不可写等情况会丢运行日志而不阻塞研究。写入器发现容量或文件问题时，每个进程最多在标准错误输出一次通用提示，不打印内部异常。正常关闭最多等 1 秒刷新队列；崩溃或突然断电可能丢最近记录。需要完整任务事件时看 SQLite/原任务接口，不能把本机运行日志当不可篡改审计。

源码不追踪运行日志，镜像也不包含现有日志。请求原 URL、查询参数、任意头、密钥、幂等键、问题/标题、原文与异常原字符串都不采集。日志仍含时间、任务编号和运行状态，不要直接上传到公开仓库。

不需要采集时，原生加 `-NoOperationalLogs` 或 `--no-operational-logs`；Docker 设置 `BP_OPERATIONAL_LOGS=0` 后重建该服务。关闭采集不会删除已有日志或改变研究数据，重新启用继续按同样的保留规则写入。此能力不迁移 SQLite；回退到不支持日志的旧版本不影响报告或任务。
