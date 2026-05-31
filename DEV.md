# Developer Guide

## Metrics Stack (Prometheus + Grafana)

Start the optional metrics stack alongside the main `infra/docker-compose.yml` services.
The API must already be running locally on port 8000 (e.g. via `python -m uvicorn hagstrust.api.fastapi_app:app --factory`).
Run `docker compose -f infra/docker-compose.metrics.yml up -d` to launch Prometheus (http://localhost:9090) and Grafana (http://localhost:3000, user `admin` / password `hagstrust`).
Prometheus scrapes `http://host.docker.internal:8000/metrics` every 15 s; the `/metrics` endpoint is auto-exposed by `prometheus-fastapi-instrumentator` and includes default HTTP counters/histograms plus the custom `ml_audit_duration_seconds` histogram.
To tear it down: `docker compose -f infra/docker-compose.metrics.yml down -v`.

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `SENTRY_DSN` | No | Sentry project DSN. Sentry is silently disabled when unset. |
| `HAGSTRUST_ENV` | No | Set to `prod` to enable JSON log output. Defaults to human-readable console logs. |
| `SENTRY_TRACES_SAMPLE_RATE` | No | Float 0–1 for Sentry performance tracing. Defaults to `0.1`. |
