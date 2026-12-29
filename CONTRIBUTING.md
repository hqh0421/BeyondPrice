# Contributing to BeyondPrice

**English** | [简体中文](#贡献说明)

Use the public default branch and [user documentation](docs/public/README.md) to establish what the code currently implements. Plans or historical evidence are not proof of a currently available feature. Update relevant documentation with changes.

- Describe the user scenario, market, evidence source, and behavior when data is missing. Preserve A-share and BTC data definitions, publication times, units and provenance; do not introduce look-ahead.
- Use synthetic or explicitly authorized samples only. Never commit real account/customer information, credentials, restricted market data, recordings, databases or local acceptance logs.
- Avoid representing demonstrations, backtests or AI output as verified returns or personalized investment advice. Production-grade quantitative backtesting and order execution are outside this public project's scope.
- The project is licensed under [Apache-2.0](LICENSE). Only contribute material you are entitled to submit under that license; identify third-party source, version and license. API access does not imply redistribution rights.

## Development and pull requests

Branch from public `main`. Use Python 3.11+ or Docker following the [README](README.md). Read and run relevant synthetic verification scripts, for example:

```bash
python scripts/verify-market-overview-cache.py
python scripts/verify-model-context.py
```

Use isolated fixtures and explicit authorization before any real provider, model, messaging or account test. In a PR, describe purpose, changed behavior, tests and unverified cases; link related issues.

## Documentation conventions

Keep the root README focused on scope, quick start and documentation navigation. Put configuration, rollback and tuning in the corresponding guides. Update both languages and use repository-relative links. When container paths, variables, ports, credentials or volumes change, update [deployment documentation](docs/public/docker-deployment.md). If base images, speech dependencies or model weights change, recheck [resource measurements](docs/public/deployment-resources.md), distinguishing measured results from recommendations and untested scenarios.

Report vulnerabilities privately following the [security policy](SECURITY.md) and respect the [Code of Conduct](CODE_OF_CONDUCT.md).

---

# 贡献说明

[English](#contributing-to-beyondprice) | **简体中文**

以公开默认分支源码和[公开文档](docs/public/README.md)为当前实现依据。历史记录和规划不等于当前功能；同轮更新受影响文档。

先阅读[公开使用和接口](docs/public/README.md)。提交变更时说明用户场景、市场范围、证据来源及失败时的显示；按 A 股和 BTC 各自口径处理数据。

- 只提交合成数据或明确获授权的样例，不提交账户、客户、密钥、真实行情、运行数据库、录屏和日志。本地验收目录、设计内参和原型不随仓库分发。
- 变更数据及规则，核对可见时间、单位和来源，不使用后来披露的数据解释过去。变更 UI，优先验证市场切换、原文、缺资料状态和取消。
- 专业回测或实盘能力不是当前版本的交付。不要把演示结果、开发日志或收益曲线包装成投资建议或真实收益。
- 项目自有代码按 [Apache-2.0](LICENSE) 提供；引用第三方代码、图标或数据时，随改动说明来源、版本和适用许可。仅有 API 访问权不等于可以重新分发数据。

## 文档变更约定

- 根 README 只讲项目用途、当前边界、最短可运行步骤与文档导航；配置、回滚和调优归对应专题页。仓库内链接用相对路径。
- 修改容器路径、环境变量、端口、凭据或数据卷时，同一个提交更新[部署手册](docs/public/docker-deployment.md)及受影响的专题页。可执行命令要在干净或隔离环境验证。
- 更新 Python 基础镜像、语音依赖或权重时，复测[部署资源](docs/public/deployment-resources.md)。注明日期、版本、环境、用例与测量口径，把实测、建议、未测场景分开。不把单机结果写成硬件最低门槛或服务承诺。
- 文档范例只用占位值和公开测试样本；私钥、账户、真实行情数据、录音、个人目录路径与内部验收记录不进公开文档。

## 开发及提交

以公开 `main` 为起点创建主题分支，按 [README](README.zh-CN.md) 使用 Python 3.11+ 或 Docker 启动。按变更范围阅读并运行合成数据验证脚本，例如：

```bash
python scripts/verify-market-overview-cache.py
python scripts/verify-model-context.py
```

真实数据、模型、消息或账户测试必须获得适当授权，并使用隔离环境。说明 PR 的目的、变更、验证结果及未验证事项；关联相关 Issue。提交即表示你有权按项目 Apache-2.0 许可证贡献相关内容；不要引入不相容的第三方代码或数据。

漏洞请按[安全政策](SECURITY.md)私密报告；并遵守[行为准则](CODE_OF_CONDUCT.md)。
