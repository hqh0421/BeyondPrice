# Docker 部署手册

从仓库根目录运行命令。Docker Desktop 须使用 Linux 容器；使用支持 `--wait` 和 Dockerfile 专属忽略规则的 Compose V2 / BuildKit。不要将本地验收服务暴露到公网。

## 目录与文档

- `docker/compose.yaml`：本地工作台的唯一基础入口。其他 `compose.*.yaml` 是可选叠加配置；`compose.saas.yaml` 是独立的 [SaaS 基础设施验证](saas-infra.md)，不能叠加到工作台。
- `docker/Dockerfile`、`docker/Dockerfile.voice` 及各自的 `*.dockerignore`：构建定义与输入白名单。构建上下文仍是仓库根目录；业务代码和静态资源不搬进 `docker/`。新增运行时代码应同时更新镜像的 COPY 和白名单。
- `docker/verify-docker.py`：本机 Docker 验收。运行使用随机项目、临时端口和专用数据卷，完成后只清理这一套测试资源。
- `docs/public/`：对外操作文档。根 README 只提供入口；具体配置按主题维护。真实密钥、数据库、录音、模型权重和部署环境文件留在本机，不提交 Git，不加入镜像构建上下文。

## 启动和检查

干净环境可直接启动基础版：

```console
docker compose -f docker/compose.yaml up -d --build --wait
docker compose -f docker/compose.yaml ps
python docker/verify-docker.py
```

打开 <http://127.0.0.1:8765/>。默认不连接真实数据供应商。可选层按用途启用：

| 用途 | 叠加文件（均在 `docker/`） | 配置依据 |
| --- | --- | --- |
| 本机加密凭据 | `compose.vault.yaml` | [凭据保险库](credential-vault.md) |
| 行情与只读账户 | `compose.live.yaml`、`compose.baostock.yaml`、`compose.galaxy-quotes.yaml`、`compose.okx-read.yaml` | [行情与账户](live-sources.md)、[来源顺序](provider-order.md) |
| 同花顺投资账本 | `compose.hithink-ledger.yaml` | [投资账本](hithink-ledger.md) |
| 离线语音 / 实时预览 | `compose.voice.yaml` / `compose.voice-stream.yaml` | [语音构建及模型配置](ai-research.md#本机语音输入) |
| 指定模型域名直连 | `compose.model-direct.yaml` | [模型与投研配置](ai-research.md) |

可选挂载优先使用绝对宿主机路径；多个 `-f` 文件的相对路径按第一个 Compose 文件所在目录解析。使用本机环境文件时，在命令中显式指定 `--env-file`，不要把真实值写进文档或示例。

## 从旧目录更新

旧命令中的根目录 `compose*.yaml` 改为 `docker/compose*.yaml`；镜像构建改用 `-f docker/Dockerfile` 或 `-f docker/Dockerfile.voice`，命令末尾仍为仓库根上下文 `.`。迁移文件位置不会修改已经运行的容器。

需要替换容器时，**保留同一个 Compose 项目名、已有叠加层、端口和原数据卷**。基础项目名仍为 `beyondprice`，原 `beyondprice_research` 和 `beyondprice_operational_logs` 可复用；加密主密钥仍使用原专用卷。先保存旧镜像标签，核对卷挂载并运行 `config --quiet`，在只会话凭据无需保留时再重建。语音版按语音文档先构建语音镜像，再用 `up --no-build`，避免基础镜像覆盖语音版。失败时切回旧镜像并用同一组叠加配置与原卷重新启动。不要执行 `down -v`，也不要为迁移重新生成主密钥。

磁盘预算和运行开销见[部署资源与实测](deployment-resources.md)。


### 深度研报取证来源

`BP_SEC_USER_AGENT` 用于 SEC 自动查询，值为获授权的组织或个人标识与有效联系邮箱。未设时不自动查询 SEC。可用 `BP_RESEARCH_PUBLIC_REFERENCE_IDS` 为指定本机实例登记已核对并可用于报告的公开披露快照，只从同标的读取已保存的公开观察。默认不登记。A 股公开备源仍由原部署开关和应用设置决定。入口、计划次数及缺项见[AI 投研](ai-research.md)。
