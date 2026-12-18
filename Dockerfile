FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258

ENV PYTHONPATH=/opt/beyondprice/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /opt/beyondprice
RUN install -d -m 0700 -o 10001 -g 10001 /var/lib/beyondprice /var/log/beyondprice

COPY LICENSE docker/entrypoint.py ./
COPY app/beyondprice/__init__.py app/beyondprice/server.py app/beyondprice/worker.py app/beyondprice/operations.py app/beyondprice/live.py ./app/beyondprice/
COPY app/beyondprice/data/__init__.py app/beyondprice/data/catalog.py app/beyondprice/data/fixtures.py app/beyondprice/data/local_pack.py app/beyondprice/data/local_repo.py app/beyondprice/data/local_service.py app/beyondprice/data/source_normalize.py app/beyondprice/data/okx_public.py app/beyondprice/data/hithink_live.py app/beyondprice/data/okx_account.py ./app/beyondprice/data/
COPY app/beyondprice/jobs/__init__.py ./app/beyondprice/jobs/
COPY app/beyondprice/research/__init__.py ./app/beyondprice/research/
COPY frontend/api.js frontend/app.js frontend/brand.svg frontend/index.html frontend/model.js frontend/styles.css frontend/view.js frontend/local-data.js frontend/local-data.css ./frontend/

COPY frontend/workbench/index.html frontend/workbench/styles.css frontend/workbench/connections.css frontend/workbench/connections.js frontend/workbench/workbench.css frontend/workbench/workbench.js frontend/workbench/session.css frontend/workbench/session.js frontend/workbench/sidebar.js frontend/workbench/preview.js frontend/workbench/app.js frontend/workbench/local-data-entry.js frontend/workbench/research-local.js frontend/workbench/pro-tools.js frontend/workbench/inline-settings.js frontend/workbench/inline-settings.css frontend/workbench/inline-market.js frontend/workbench/inline-market.css ./frontend/workbench/
COPY frontend/workbench/brand/mark-mono.svg ./frontend/workbench/brand/

USER 10001:10001
STOPSIGNAL SIGINT
HEALTHCHECK --interval=10s --timeout=4s --start-period=5s --retries=3 \
    CMD ["python", "entrypoint.py", "check"]
CMD ["python", "entrypoint.py"]
