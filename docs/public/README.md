# BeyondPrice 0.1.0 本地试用

**没有生产鉴权，只供本机单人试用。** 同源前端与 API 只接受对应端口的 localhost / 127.0.0.1，拒绝跨站请求。不要反代到公网、改为对外发布或挂入共享容器网络。

## 启动与复验

在仓库根目录执行，默认访问 http://127.0.0.1:8765。两种方式选一种：

- **Docker Desktop（Linux 容器）或本机 Docker Engine**：`docker compose up -d --build --wait`，用 `docker compose ps` 查看是否 healthy，并从宿主机打开 [/api/v1/ready](http://127.0.0.1:8765/api/v1/ready)。启动只需 Docker 和支持 `--wait` 的 Compose；固定摘要的 Python 3.12 基础镜像不在缓存时需先下载。代码更新后重复运行启动命令。日志用 `docker compose logs --tail=30 workspace` 查看。
- **原生 Python 3.11+**：Windows 运行 `.\scripts\run-local.ps1`，可用 `-Port 18765` 换端口。其他平台可设置 `PYTHONPATH=app` 再运行 `python -m beyondprice.server`。原生服务始终绑定 127.0.0.1，默认写入 `.local`。

Docker 端口冲突时，PowerShell 在启动前运行 `$env:BP_PORT='18765'`，随后改用 http://127.0.0.1:18765。选择 1024–65535 内空闲端口；容器与宿主端口须一致，不能只修改端口映射。Compose 在项目独立网桥中启动一个非 root 进程，根文件系统只读；仅宿主 127.0.0.1 发布端口。应用不调用外部模型或行情源，网桥本身并非断网沙箱。

Docker 使用项目专属的 `research` 命名卷，挂载于 `/var/lib/beyondprice`。SQLite 保存问题、作业和证据，**并非加密存储，请勿输入敏感内容**。运行 `docker compose down` 停止并保留卷；同一项目重建后可按原 run_id 读回记录。不可随意使用 `down -v`，这会删除卷。Docker 和原生数据互不共享。运行日志与研究数据分开，查看路径、关联方式和保留规则见[本机运行日志](operational-logs.md)。

开发者可用宿主 Python 3.11+ 执行 `python scripts/verify-docker.py`。脚本使用随机项目名、临时端口和专用卷，从宿主机检查页面、同源边界、A 股证据、BTC 缺口，再替换容器核对报告、证据、幂等记录和脱敏日志，最后只回收本次验收资源。新增运行文件时须同时更新 `.dockerignore` 和 `Dockerfile` 的显式清单，否则镜像中不可见。

## 研究历史

桌面右上角打开「研究历史」，按标题、原问题或代码搜索当前数据库内已结束的 A 股和加密货币研究，每次显示 20 条。「加载更多」可读更早记录。搜索按字面匹配，`%`、`_` 不会作为通配符。选择记录会打开原标的与冻结报告、证据，不重新提交；失败或停止的记录不展示报告。

重命名只改展示标题（最多 80 字，留空恢复原始问题）。归档会从未归档列表与自动接回中隐藏旧记录；在「已归档」仍可打开原研究，也可恢复，不会删除报告。刷新或保留卷重建后仍有效。如果另一窗口先改了同一条记录，页面会提示刷新后重试，不覆盖对方的修改。未结束任务不可归档，不会被同标的旧报告覆盖。这不是多轮会话、跨设备同步或删除功能。

## 接回任务

页面重新加载时，先读取当前数据库的原任务编号。任务未结束就继续查询，也可停止；刷新前刚结束则显示该标的最近一次结果。Docker 替换容器后只要保留原卷，也沿用旧任务；如果旧进程持有工作租约，需要等租约到期才会接续。恢复只查询，不会重发问题。

如果本机任务无法核对，先点「重新核对任务」，页面不会开放发送。同一标的一次只允许一个未结束任务，两个窗口并发也不会重复创建；A 股与 BTC 可分别进行。旧数据库如果有很多在途任务，先从研究历史查看或等待已列出的任务结束，再重新核对。

## 快照与跨版本追溯

提交研究时，服务把当时可见的事实、证据和市场口径作为一份快照，与任务一起保存到当前 SQLite。之后再运行同一任务、读取已保存报告或按快照 ID 查资料，使用的是当时的快照，而不是当前代码中的样本。已完成报告带完整 SHA-256 摘要 `snapshot_hash`，可与快照接口核对；旧版本报告不会补写摘要。

较老的记录可能只保存了原快照 ID。仍能精确复原时才允许查看；找不到或无法校验时，接口返回 `404 FROZEN_SNAPSHOT_UNAVAILABLE`，不拿新版资料替代。已有报告和已保存引用依然可回看。这个机制只保证当前本地数据库里的合成资料可追溯，不代表实时数据，也不会跨设备同步。

## 离线数据契约

[行情与披露适配契约](source-contracts.md)仅用于离线合成验收，尚未接入工作台或 Docker。

## 合成样本

A 股样例：标的 DEMO-CN-EQUITY-A。合成报告在 2026-12-14T01:00:00Z 首次可见，2026-12-18T01:00:00Z 更正；更正生成新快照，旧研究保留当时资料。
BTC 样例：标的 BTC-USDT。合成场所与交易对固定；2026-12-17T07:00:00Z 有缺口，07:05Z 同场所确认后才可作窗口比较。合成报价不代表现实市场价格。建议用资料时点比较几个结果。

| 本机 API | 说明 |
| --- | --- |
| GET /api/v1/health, GET /api/v1/instruments | 服务和合成标的 |
| GET /api/v1/ready | 工作线程存活且能查询 SQLite 时 200，否则 503；非交易或行情检查 |
| GET /api/v1/research-workspace | 当前范围最多 30 条未结束任务及各标的最近终态，只读、无查询参数；overflow 表示还有未列出的任务 |
| GET /api/v1/research-history | view=recent 或 archived，q=字面关键词，after=同筛选条件的续页游标；每页最多 20 |
| POST /api/v1/research-history/{id} | JSON version 及 title（字符串或 null）或 archived（布尔值），仅改终态研究的展示信息；版本冲突返回 409 HISTORY_CONFLICT |
| GET /api/v1/research-runs | 兼容旧客户端的未归档近期列表，最多 30 条；按创建时间、记录编号倒序，不含报告与任务载荷，不接受查询参数 |
| POST /api/v1/research-runs | JSON instrument_id 和 question，as_of 可选，需 Idempotency-Key；同标的仍有未结束任务时，新键返回 409 INSTRUMENT_BUSY，同键重放仍返回原编号 |
| GET /api/v1/research-runs/{id}, GET /api/v1/research-runs/{id}/evidence | 作业对应报告与冻结证据 |
| GET /api/v1/jobs/{id}, GET /api/v1/jobs/{id}/events?after=… | 状态和基于游标的进度 |
| POST /api/v1/jobs/{id}/cancel | 停止未完成的本地作业；已完成则保留真实终态 |
| GET /api/v1/snapshots/{id} | 读取研究保存的合成快照及 SHA-256；不可复核则返回 404 |

verified 是合成数据内部能核对，limited 表示有可核事实但资料不全，abstained 是证据或请求不满足条件；都不是预测或投资建议。当前没有真实行情、账户、模型或下单接口。
