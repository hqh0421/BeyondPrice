# 价格之外 · BeyondPrice

**看生意，不只看价格。** 桌面优先的双市场只读投研工作台。只展示来自已接入数据源的行情；没有数据就留空，不用样例补齐。

## 本地运行

从项目根目录选择一种方式，打开 http://127.0.0.1:8765。当前仅供本机单人使用，不要发布到公网或共享网络。

```console
docker compose -f docker/compose.yaml up -d --build --wait
docker compose -f docker/compose.yaml ps
```

也可用 Python 3.11+：Windows 运行 `.\scripts\run-local.ps1`，其他平台设置 `PYTHONPATH=app` 后运行 `python -m beyondprice.server`。默认没有外部配置、不会请求外部数据；在「数据与设置」配置后才可取数。[官方行情、只读账户与启动配置](docs/public/live-sources.md)说明如何用已有私有文件长期启用。

- [桌面工作台](docs/public/workbench.md)：真实 A 股/加密货币行情、自选、行情摘要、研究日志及账户设置。
- [使用与验收](docs/public/README.md)：隔离 Docker 检查、数据与日志。
- [Docker 部署手册](docs/public/docker-deployment.md)：配置目录、叠加层、验收和回滚。
- [SaaS 基础设施](docs/public/saas-infra.md)：独立部署基线，不代表付费服务已上线。

外部大模型、真实公告原文、正式回测及策略执行未上线。不会发出任何订单，也不提供个性化投资建议。既有开发资料和记录不自动删除，不出现在桌面。

[Apache License 2.0](LICENSE) 适用于本项目可授权的自有代码。品牌标识保留权利；仓内标识用于原样显示本应用，不构成商标授权、背书或重命名许可。市场数据、第三方标识和商业服务的使用、存储及再分发权限另行核验。仓库不包含第三方行情、账户数据或凭证。
