# Hagstrust

CS2 player-identity system: parse demos, extract 7-channel motor tensors, embed
with a 1D-CNN encoder, and identify players by mouse-motion shape. The canonical
benchmark (by_player, 24 held-out players) reaches **99.3% recall@5**. Cross-game
transfer is an explicit design goal; validation against a second game is pending.

---

## Quickstart (local dev)

```powershell
# 1 — start Postgres (Docker)
docker compose -f infra\docker-compose.yml up -d

# 2 — start backend + frontend
.\dev-up.ps1

# 3 — open the SPA
start http://127.0.0.1:5173
```

See `DEV.md` for flags (`-NoDocker`, `-NoFrontend`, `-Quiet`), prerequisites,
and process-management details. For remote access over Cloudflare Tunnel see
`deploy/README.md`.

---

## Operator console pages

| Hash route   | Page component             | Purpose                                         |
|--------------|----------------------------|-------------------------------------------------|
| `#analyze`   | `AnalyzePage.tsx`          | Upload demos, watch parsing progress            |
| `#heatmap`   | `HeatmapPage.tsx`          | Position heatmap on map radar                   |
| `#adapters`  | `AdaptersPage.tsx`         | Registered game adapters                        |
| `#batches`   | `BatchesPage.tsx`          | Ingest batch status                             |
| `#embeddings`| `EmbeddingAtlasPage.tsx`   | UMAP atlas of motor-encoder embeddings          |
| `#neighbors` | `NeighborExplorerPage.tsx` | Pick a (player, match), inspect top-K by cosine |
| `#audit`     | `AuditPlaygroundPage.tsx`  | Toggle channels / magnitude-removal, watch recall@K |
| `#identify`  | `RoundIdentifierPage.tsx`  | Per-round single-segment player identification  |

Default view: `#analyze`.

---

## ML pipeline at a glance

- **Parse** — `awpy`-based demo parser writes per-tick, per-shot, per-round tables
- **7 channels** (per timestep @ 16 Hz, padded/truncated to 1024 steps): `d_yaw`, `d_pitch`, `d2_yaw`, `d2_pitch`, `speed`, `v_z`, `firing`
- **1D-CNN encoder** — five strided Conv1d+BN+GELU blocks, adaptive average pool, linear projection to **128-d**, L2-normalised
- **Training** — SupConLoss (temperature 0.1), 40 epochs, 121 pro players, 238 CS2 demos, 45,061 round-segments
- **Cosine recall** — by_player canonical recall@5 = **99.3%**; per-round (no mean-pool) = **77.3%**; cross-game proxy (mouse-only + magnitude removed) = **98.8%** (CS2-only proxy — cross-game validation pending)

Full audit results (9 stress tests, 6 leakage hypotheses): [`data/ml/REPORT.md`](data/ml/REPORT.md).

---

## Where to look

| Path                                    | Role                                                    |
|-----------------------------------------|---------------------------------------------------------|
| `src/hagstrust/ml/motor_channels.py`    | Channel definitions and tensor extraction               |
| `src/hagstrust/api/fastapi_app.py`      | API factory: routers (games, jobs, heatmap, maps, ml) + `/v1/batches/plan`, `/v1/adapters`, `/v1/batches/{…}/status`, `/v1/health` |
| `infra/docker-compose.yml`              | Compose services: `postgres` (only service on main)     |
| `frontend/src/lib/hashRoute.ts`         | SPA routing — VALID_VIEWS definition                    |
| `frontend/src/pages/`                   | One `.tsx` per hash route (8 files)                     |
| `data/ml/REPORT.md`                     | Recall numbers, leakage audit, stress tests             |
| `DEV.md`                                | Local dev launcher docs                                 |
| `deploy/README.md`                      | Cloudflare Tunnel + Access deploy guide                 |

---

## Status

### Landed on main

- Demo parsing pipeline (awpy-based, fallback-safe)
- Motor tensor extraction — 7 channels, 1024 timesteps @ 16 Hz
- 1D-CNN encoder training + SupConLoss (checkpoints in `data/ml/checkpoints/`)
- Full recall audit: 9 stress tests, 6 leakage hypotheses verified
- FastAPI backend with routers: games, jobs, heatmap, maps, ml
- Operator SPA (React + Vite): all 8 hash routes wired
- `dev-up.ps1` / `dev-down.ps1` / `dev-status.ps1` local launchers
- Cloudflare Tunnel deploy guide (`deploy/README.md`)
- Postgres schema (`infra/docker-compose.yml` + `infra/postgres/`)

### In-flight (pending merge from active worktrees)

The following worktrees exist but are not yet on main (`git worktree list`):

- `worktree-wf_bd19affb-484-1` through `-484-5` — in-flight lanes
- `worktree-agent-a3b6c4f…`, `worktree-agent-a63da84…`, `worktree-agent-a74eee0…` — agent worktrees

Work known to be in those lanes (not landed): CI (no `.github/workflows` on
main), hash dedup, observability, OAuth, atlas refresh, retention policy,
Heatmap playback mode, Google OAuth backend scaffold.

---

## License

No license declared yet.
