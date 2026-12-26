# 价格之外 · BeyondPrice

**简体中文** · [English](README.en.md)

**开发/检索入口：[现行上下文与白名单](docs/public/CURRENT_CONTEXT.md)**；当前功能、待验收和历史参考分开，禁止默认从旧版本或旧分支取用。

**看盘，不只看价格。** BeyondPrice 是面向 A 股与加密市场的本地只读投研工作台。把行情、基本面与宏观数据放在同一处，从一个问题出发，核对支持结论的证据。

![价格之外：只读投研流程](docs/public/assets/research-workflow.zh-CN.svg)

[快速开始](#快速开始) · [部署与资源](docs/public/deployment-resources.md) · [使用手册](docs/public/README.md) · [贡献指南](CONTRIBUTING.md)

## 能做什么

- **看市场**：指数、K 线、自选、全球宏观观察，区分最新可用数据与来源时间。
- **做研究**：配置模型后直接提问，按需查询公开数据。历史报告保留当时的证据快照，可从引用跳回资料；引用不代表结论已核实。
- **看账户**：授权后只读查看股票投资账本与 OKX 账户。不会发送订单，不提供个性化投资建议。
- **在本机转写**：可选离线语音和流式预览，不要求显卡，不把音频交给外部模型。

当前交付面向本机单用户。正式量化回测、策略执行和多租户生产 SaaS 不在当前交付范围。

## 快速开始

需要 Docker Desktop（Linux 容器）或 Docker Engine + Compose V2。克隆仓库后，在项目根目录执行：

```console
docker compose -f docker/compose.yaml up -d --build --wait
```

打开 <http://127.0.0.1:8765/>。默认只监听本机，不带真实供应商凭据、不调用模型。先体验工作台，再按需配置行情和模型。不要直接暴露到公网。

不使用 Docker 时，可用 Python 3.11+ 原生运行；Windows 用 `.\scripts\run-local.ps1`，其他平台设置 `PYTHONPATH=app` 后运行 `python -m beyondprice.server`。详见[本地使用与验收](docs/public/README.md)。

## 文档导航

| 如果你想…… | 看这里 |
| --- | --- |
| 估算镜像、模型、CPU、内存和磁盘 | [部署资源与实测口径](docs/public/deployment-resources.md) |
| 配置可选服务、保留数据卷、更新或回滚 | [Docker 部署手册](docs/public/docker-deployment.md) |
| 设置行情、账户或本地密钥 | [行情与只读账户](docs/public/live-sources.md) · [凭据保险库](docs/public/credential-vault.md) |
| 设置多渠道消息提醒 | [钉钉、飞书、企微的通知与授权](docs/public/im-notifications.md) |
| 使用 AI 投研、证据回放或离线语音 | [AI 投研手册](docs/public/ai-research.md) |
| 了解架构与后续计划 | [投研数据](docs/public/research-data.md) · [投研路线图（规划）](docs/public/research-roadmap.md) · [SaaS 基础设施边界（参考）](docs/public/saas-infra.md) |

`app/` 放后端，`frontend/workbench/` 放工作台，`docker/` 放容器配置和验收脚本，`docs/public/` 放公开文档。贡献前请读[贡献指南](CONTRIBUTING.md)。

## 许可证与数据权利

项目代码采用 [Apache-2.0](LICENSE)。商标、品牌素材、模型与第三方行情不随项目代码授权；使用、保存、商用或再分发前请核对各自许可。提交问题或补丁时，请勿附带真实密钥、账户资料、录音或数据库。
