# BeyondPrice · 价格之外

**English** | [简体中文](README.zh-CN.md)

**Look beyond the price.** BeyondPrice is a local, read-only research workspace for China's A-share and BTC markets. It brings market, fundamental, and macroeconomic data into one place so you can start with a question and review the evidence behind a conclusion.

![BeyondPrice: read-only research workflow](docs/public/assets/research-workflow.en.svg)

[Quick start](#quick-start) · [Deployment and resources](docs/public/deployment-resources.md) · [User guide](docs/public/README.md) · [Contributing](CONTRIBUTING.md)

## What you can do

- **Follow the markets:** indices, candlestick charts, watchlists, and global macroeconomic observations, with the latest available data distinguished from its source timestamp.
- **Conduct research:** ask questions after configuring a model and retrieve public data as needed. Historical reports retain their evidence snapshots; follow citations back to the underlying material. A citation does not mean the conclusion has been independently verified.
- **View accounts:** after authorization, view stock investment ledgers and OKX accounts in read-only mode. BeyondPrice does not submit orders or offer personalized investment advice.
- **Transcribe locally:** optional offline speech transcription and streaming previews do not require a GPU or send audio to an external model.

The public code targets a single local user. It does not execute orders or provide production-grade quantitative backtesting or multi-tenant SaaS. Data availability, model quality and provider integrations depend on configuration, authorization and provider availability; never treat generated research as verified investment advice.

## Quick start

Requires Docker Desktop (Linux containers) or Docker Engine with Compose V2. Clone the repository and run the following command from its root:

```console
docker compose -f docker/compose.yaml up -d --build --wait
```

Open <http://127.0.0.1:8765/>. By default, the service listens on the local machine only, contains no real provider credentials, and does not call models. Explore the workspace first, then configure market data and models as needed. Do not expose it directly to the public internet.

Alternatively, run natively with Python 3.11+. On Windows, use `.\scripts\run-local.ps1`; on other platforms, set `PYTHONPATH=app` and run `python -m beyondprice.server`. See [Local usage and acceptance checks](docs/public/README.md) for details.

## Architecture

![BeyondPrice software architecture](docs/public/assets/architecture.en.svg)

The browser workbench calls the local Python HTTP API. Market and account integrations, research orchestration, evidence snapshots, workspace settings, optional voice and notification features are separate modules. Authorized providers and configured models are external dependencies; the application stores research state, configuration and logs locally.

## Documentation

The linked in-depth project documentation is currently maintained in Chinese. This English README provides the corresponding overview and navigation.

| If you want to… | Read |
| --- | --- |
| Estimate image size, model, CPU, memory, and disk requirements | [Deployment resources and measurement methodology](docs/public/deployment-resources.md) |
| Configure optional services, retain data volumes, update, or roll back | [Docker deployment guide](docs/public/docker-deployment.md) |
| Configure market data, accounts, or local credentials | [Market data and read-only accounts](docs/public/live-sources.md) · [Credential vault](docs/public/credential-vault.md) |
| Configure multi-channel notifications | [DingTalk, Feishu, and WeCom notifications and authorization](docs/public/im-notifications.md) |
| Use AI research, evidence replay, or offline speech transcription | [AI research guide](docs/public/ai-research.md) |
| Understand the architecture and future plans | [Research data](docs/public/research-data.md) · [Research roadmap (planned)](docs/public/research-roadmap.md) · [SaaS infrastructure boundaries (reference)](docs/public/saas-infra.md) |

The backend is in `app/`, the workspace is in `frontend/workbench/`, container configuration and acceptance scripts are in `docker/`, and public documentation is in `docs/public/`. Read the [contributing guide](CONTRIBUTING.md) before contributing.

## Development

Run the native server as described above for local development. The repository includes targeted verification scripts, for example [market overview cache](scripts/verify-market-overview-cache.py), [research stream](scripts/verify-research-stream.py), and [model context](scripts/verify-model-context.py). Read each script before running it, use isolated synthetic data, and avoid real provider charges or account access.

## License and data rights

Project code is licensed under [Apache-2.0](LICENSE). Trademarks, branding assets, models, and third-party market data are not licensed under the project code license. Check their respective terms before using, storing, commercializing, or redistributing them. Never include real credentials, account information, recordings, or databases in issues or patches.

## Community

[Contributing](CONTRIBUTING.md) · [Security Policy](SECURITY.md) · [Code of Conduct](CODE_OF_CONDUCT.md)
