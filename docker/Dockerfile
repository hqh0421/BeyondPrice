ARG BP_CORE_BASE_IMAGE=python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258
FROM ${BP_CORE_BASE_IMAGE}

ENV PYTHONPATH=/opt/beyondprice/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /opt/beyondprice
RUN install -d -m 0700 -o 10001 -g 10001 /var/lib/beyondprice /var/log/beyondprice

COPY LICENSE docker/entrypoint.py ./
COPY app/beyondprice/__init__.py app/beyondprice/server.py app/beyondprice/worker.py app/beyondprice/operations.py app/beyondprice/live.py app/beyondprice/model_settings.py app/beyondprice/local_cli_models.py app/beyondprice/workspace.py ./app/beyondprice/
COPY app/beyondprice/account_cache.py app/beyondprice/credential_vault.py app/beyondprice/notifications.py app/beyondprice/market_alerts.py app/beyondprice/watch_quotes.py app/beyondprice/market_overview.py app/beyondprice/derivatives_cache.py ./app/beyondprice/
COPY app/beyondprice/data/research_sources.py app/beyondprice/data/research_model.py ./app/beyondprice/data/
COPY app/beyondprice/research_studio.py app/beyondprice/ai_research.py app/beyondprice/factor_pool.py ./app/beyondprice/
COPY app/beyondprice/agent_research.py app/beyondprice/ai_intent.py app/beyondprice/ai_public_tools.py app/beyondprice/ai_macro_tools.py ./app/beyondprice/
COPY app/beyondprice/ai_attachments.py ./app/beyondprice/
COPY app/beyondprice/local_voice.py app/beyondprice/local_voice_stream.py ./app/beyondprice/
COPY app/beyondprice/data/hithink_ledger_oauth.py ./app/beyondprice/data/
COPY app/beyondprice/data/__init__.py app/beyondprice/data/catalog.py app/beyondprice/data/fixtures.py app/beyondprice/data/local_pack.py app/beyondprice/data/local_repo.py app/beyondprice/data/local_service.py app/beyondprice/data/source_normalize.py app/beyondprice/data/ttl_cache.py app/beyondprice/data/okx_public.py app/beyondprice/data/okx_derivatives.py app/beyondprice/data/hithink_live.py app/beyondprice/data/hithink_events.py app/beyondprice/data/disclosure_versions.py app/beyondprice/data/hithink_statements.py app/beyondprice/data/baostock_daily.py app/beyondprice/data/ashare_public.py app/beyondprice/data/ashare_research.py app/beyondprice/data/valuation_engine.py app/beyondprice/data/ashare_failover.py app/beyondprice/data/exchange_calendar.py app/beyondprice/data/okx_account.py app/beyondprice/data/hithink_ledger.py app/beyondprice/data/global_context.py app/beyondprice/data/index_quotes.py ./app/beyondprice/data/
COPY app/beyondprice/jobs/__init__.py ./app/beyondprice/jobs/
COPY app/beyondprice/research/__init__.py ./app/beyondprice/research/

COPY frontend/workbench/index.html frontend/workbench/styles.css frontend/workbench/connections.css frontend/workbench/connections.js frontend/workbench/hithink-ledger.js frontend/workbench/global-context.js frontend/workbench/app.js frontend/workbench/workspace.js frontend/workbench/display-preferences.js frontend/workbench/model-settings.js frontend/workbench/model-settings.css frontend/workbench/notification-settings.js frontend/workbench/market-alert-settings.js frontend/workbench/inline-settings.js frontend/workbench/inline-settings.css frontend/workbench/market-chart.js frontend/workbench/index-quotes.js frontend/workbench/market-board.js frontend/workbench/market-board.css frontend/workbench/inline-market.js frontend/workbench/inline-market.css ./frontend/workbench/
COPY frontend/workbench/brand/mark-mono.svg ./frontend/workbench/brand/
COPY frontend/workbench/research-document.js ./frontend/workbench/
COPY frontend/workbench/ai-research.js ./frontend/workbench/
COPY frontend/workbench/turn-rail.js frontend/workbench/turn-rail.css ./frontend/workbench/
COPY frontend/workbench/factor-pool.js frontend/workbench/derivative-cache.js ./frontend/workbench/
COPY frontend/workbench/ai-tools.js frontend/workbench/ai-tools.css frontend/workbench/ai-history.js frontend/workbench/ai-history.css ./frontend/workbench/
COPY frontend/workbench/ai-voice.js frontend/workbench/ai-voice-worklet.js frontend/workbench/ai-voice.css ./frontend/workbench/
COPY frontend/workbench/page-sections.js frontend/workbench/page-sections.css ./frontend/workbench/

USER 10001:10001
STOPSIGNAL SIGINT
HEALTHCHECK --interval=10s --timeout=4s --start-period=5s --retries=3 \
    CMD ["python", "entrypoint.py", "check"]
CMD ["python", "entrypoint.py"]
