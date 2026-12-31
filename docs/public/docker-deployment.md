# Docker 部署手册

> 生产发布使用 [安全加固研究镜像](hardened-research-image.md) 流程及严格供应链门禁。下方开发示例不代表生产验收。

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


## 启用千智 Harness 深研（可选）

普通镜像仍可运行快问及标准投研，未安装 SDK 时明确关闭自动深研。SDK 源码固定为独立 [qianzhi-harness](https://github.com/hqh0421/qianzhi-harness) `1579d685a3522c65a0654d6c50017146ffb3324e`，版本 0.4.0.dev8（独立开发候选，部署镜像仍须复验）。构建前在宿主机准备轮包目录，不将轮包、个人配置或密钥加入Git；仅支持 Linux amd64 Python 3.12 的当前锁。

```bash
python docker/prepare-harness-wheelhouse.py --sdk-repo /path/to/qianzhi-harness --output /tmp/bp-harness-wheels --download
docker build -f docker/Dockerfile -t beyondprice-core:local .
docker build --pull=false --network=none -f "$PWD/docker/Dockerfile.harness" --build-arg BP_RUNTIME_IMAGE=beyondprice-core:local -t beyondprice-harness:local /tmp/bp-harness-wheels
BP_HARNESS_IMAGE=beyondprice-harness:local docker compose -f docker/compose.yaml -f docker/compose.harness.yaml up -d --no-build --pull never
```

轮包准备校验发布 wheel 的固定 SHA256（cb2fa626ac26a56c1d9a8b285d0c1d1b4b0fb1fc19c140d21d3a9ba79e108acb）、全部固定SDK模块源码（归一化Windows行尾）及许可证、13个构建依赖SHA256；安装在镜像构建阶段离线完成。镜像导入后通过 `/api/v1/ai-research/capabilities` 确认 `deep=true`。可选 `BP_RESEARCH_DEEP_PRICE` 仅本地部署环境设置为 JSON，例如 `{"profile_id":"<32位当前模型ID>","model_revision":"<32位当前版本>","input_cny_per_million":"1.00","output_cny_per_million":"2.00","max_cny":"0.10"}`（数字为接口演示而非厂商报价）。费率须用户核实且绑定当前模型版本，保守请求量预留不是精确账单；未配置时UI明确提示金额无硬上限。

验收：`python docker/verify-docker.py --image sha256:<本机SDK镜像ID> --require-harness` 使用一个独立临时容器、合成两发行人、真实SDK与Mock、持久化及静态页面；不会触发付费模型、真实账户或真实SEC。临时资源全部回收。
