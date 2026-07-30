# Local development

Three PowerShell helpers at the repo root drive the whole stack:

```powershell
.\dev-up.ps1       # start Postgres (docker) + backend + frontend
.\dev-status.ps1   # health snapshot of all three
.\dev-down.ps1     # stop everything
```

## Quick start

```powershell
.\dev-up.ps1
```

Two console windows open ("hagstrust backend (uvicorn)" and
"hagstrust frontend (vite)"). The launcher waits for
`GET /v1/health` to return 200 and then prints the URLs:

```
app:  http://127.0.0.1:5173
api:  http://127.0.0.1:8000
docs: http://127.0.0.1:8000/docs
```

Hash routes inside the SPA:

| Hash | Page |
|---|---|
| `#analyze` | Upload demos, watch parsing progress |
| `#heatmap` | Position heatmap on map radar |
| `#embeddings` | UMAP atlas of motor-encoder embeddings |
| `#neighbors` | Pick a (player, match), inspect top-K by cosine |
| `#audit` | Toggle channels / magnitude-removal, watch recall@K change |
| `#identify` | Per-round single-segment player identification |
| `#adapters` | Registered game adapters |
| `#batches` | Ingest batch status |

## Flags

| Flag | Effect |
|---|---|
| `-NoDocker` | Don't run `docker compose up` (Postgres already running or not needed) |
| `-NoFrontend` | Backend only - useful for API smoke tests |
| `-Quiet` | Hide consoles, redirect output to `.dev-logs/{backend,frontend}.{out,err}.log` |

## Prerequisites (one-time)

- Python venv at `.venv\` with deps installed (`uv sync` from repo root)
- Node 20+ for the frontend (`npm install` runs automatically on first dev-up)
- Docker Desktop running, only if you need Postgres (heatmap, jobs)
- ML artefacts already on disk in `data/ml/`:
  - `atlas.json`, `atlas_embeddings.npz`
  - `checkpoints/motor_encoder_by_player.pt`
  - `tensors/*.npz`

If `data/ml/atlas_embeddings.npz` is missing, regenerate with:
```powershell
.\.venv\Scripts\python.exe scripts\precompute_embedding_atlas.py
```

## How processes are tracked

`.dev-pids.json` (gitignored) holds the backend + frontend PIDs that
`dev-up.ps1` spawned. `dev-down.ps1` reads that file and runs
`taskkill /T /F` on each PID (kills the whole tree, so child processes
like vite die too) plus `docker compose down`.

If something is stuck and you can't `dev-down.ps1`, kill by window title:
```powershell
Get-Process | Where-Object MainWindowTitle -match 'hagstrust' | Stop-Process -Force
```

## Background hooks

Two fire-and-forget behaviours run automatically after the stack starts:

### ML warmup on boot

After `dev-up.ps1` confirms `/v1/health` returns 200, it spawns
`scripts/_dev-warmup.ps1` in a hidden PowerShell window. That script POSTs
`/v1/ml/audit` with the canonical payload (`channels_keep=[0..6]`,
`magnitude_removed=false`, `ks=[5]`) to force the lazy torch model load while
you are still reading the URL banner. The warmup window closes silently once the
request completes (or after 60 s if the backend is slow).

- In `-Quiet` mode the warmup window is hidden and produces no output.
- Pass `-Verbose` to `dev-up.ps1` to see `[warmup]` progress lines in the
  hidden console.

### Atlas auto-refresh after analyze jobs

When `AnalyzeJobRunner` finishes persisting a new batch to Postgres it
schedules `scripts/precompute_embedding_atlas.py` as a fire-and-forget
`asyncio` subprocess. The job-done response is sent to the client first; the
atlas rebuild runs in the background and updates `data/ml/atlas.json` and
`data/ml/atlas_embeddings.npz`. The next `GET /v1/ml/atlas` call (or frontend
page refresh) picks up the new data automatically.

Set `HAGSTRUST_AUTO_REFRESH_ATLAS=false` (or `0` / `no`) to disable this
behaviour, e.g. during bulk ingestion or automated tests:

```powershell
$env:HAGSTRUST_AUTO_REFRESH_ATLAS = 'false'
.\dev-up.ps1
```

The precompute script handles missing tensors gracefully — if
`data/ml/tensors/` is empty the atlas is simply not updated and a warning is
logged.

## Going public

The local-dev scripts here are for `127.0.0.1`-only. If you want to
expose this from the same machine via Cloudflare Tunnel, see
`deploy/README.md` instead - separate set of launchers + Cloudflare
Access policy + Task Scheduler reboot-survival.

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

## Retention Policy — `data/uploads/`

Upload directories (`data/uploads/<job_id>/`) accumulate `.dem` files as jobs are processed.
The cleanup script removes terminal jobs (status `done` or `failed`) once they are old enough.

### Defaults

| Flag | Default | Description |
|------|---------|-------------|
| `--max-age-days` | 7 | Delete terminal jobs whose `finished_at` is older than this many days |
| `--max-size-gb` | *(off)* | When set, evict oldest terminal jobs until `data/uploads/` is under this cap |
| `--dry-run` | *(off)* | Print what would be deleted — make no filesystem changes |

### How the decision is made

1. The script lists all UUID-named subdirectories of `data/uploads/`.
2. It queries `processing_jobs` for rows whose `id` matches a directory name **and** whose
   `status` is `done` or `failed`.
   Directories with no matching DB row (e.g. still being written) are skipped entirely.
3. Among confirmed terminal jobs, those with `finished_at < now() - max_age_days` are queued
   for deletion.
4. If `--max-size-gb` is also given and the total upload directory size exceeds the cap *after*
   age-based deletions, the oldest remaining terminal jobs are removed first until under cap.
5. If Postgres is unreachable the script logs a warning and exits 0 — no files are touched.

`data/ml/` tensors are **never** touched by this script; they are keyed by `match_id` and
are intentionally cumulative.

### Manual run

```powershell
# Preview what would be deleted (no changes)
.venv\Scripts\python.exe scripts\cleanup_uploads.py --dry-run --max-age-days 7

# Actually delete, also cap total size at 20 GB
.venv\Scripts\python.exe scripts\cleanup_uploads.py --max-age-days 7 --max-size-gb 20
```

### Scheduled task (Windows)

```powershell
# Elevated PowerShell — registers a daily 03:00 task (idempotent)
.\deploy\host\install-cleanup-cron.ps1

# Override defaults at install time
.\deploy\host\install-cleanup-cron.ps1 -MaxAgeDays 14 -MaxSizeGb 50
```

The task is named `HagstrustCleanupUploads`. To remove it:

```powershell
Unregister-ScheduledTask -TaskName HagstrustCleanupUploads -Confirm:$false
```
