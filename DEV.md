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

## Going public

The local-dev scripts here are for `127.0.0.1`-only. If you want to
expose this from the same machine via Cloudflare Tunnel, see
`deploy/README.md` instead - separate set of launchers + Cloudflare
Access policy + Task Scheduler reboot-survival.
