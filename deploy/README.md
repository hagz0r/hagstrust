# Private deploy via Cloudflare Tunnel + Access

Single-machine deploy of the Hagstrust operator console (backend + frontend +
local Postgres/Qdrant) exposed via Cloudflare Tunnel to one email-restricted
identity. No port forwarding, no public ingress, ~zero infra cost.

Topology:

```
internet ── Cloudflare edge ── Cloudflare Tunnel ── cloudflared (Windows service)
                │ Access policy (email-restricted)        │
                ▼                                         │
     app.<domain>  ────────────────── 127.0.0.1:4173 ── frontend (vite preview)
     api.<domain>  ────────────────── 127.0.0.1:8000 ── uvicorn FastAPI
                                                        ├─ data/ml/* (local FS)
                                                        ├─ Postgres :5432 (docker)
                                                        └─ Qdrant   :6333 (docker)
```

---

## Prerequisites (one-time)

- Windows 10/11 host with Docker Desktop installed (the dev box you've been
  using). Docker Desktop set to auto-start on log-on.
- Python 3.11 venv at `.venv\` with deps from `pyproject.toml` (already in
  place if you've been running `train_motor_encoder.py` etc.).
- Node.js 20+ for the frontend build.
- ML artefacts present on disk:
  - `data/ml/atlas.json`
  - `data/ml/atlas_embeddings.npz`
  - `data/ml/checkpoints/motor_encoder_by_player.pt`
  - `data/ml/tensors/*.npz`
- A domain on Cloudflare (free tier OK). If you don't have one yet, see
  "Stopgap: TryCloudflare without a domain" at the bottom.

---

## Stage 0 — Cloudflare account + tunnel + Access (manual, ~15 minutes)

### 0.1 Install cloudflared

Download the Windows installer from
<https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/>
and install it. Verify:

```powershell
cloudflared --version
```

### 0.2 Log into Cloudflare from the CLI

```powershell
cloudflared tunnel login
```

This opens a browser, you pick your domain, and a cert is dropped at
`%USERPROFILE%\.cloudflared\cert.pem`.

### 0.3 Create the tunnel + credentials

```powershell
cloudflared tunnel create hagstrust
```

Output prints the tunnel UUID and the path to the credentials JSON. Copy
both — you'll paste them into `config.yml` in a second.

### 0.4 Route DNS

Replace `<your-domain>` with your actual domain (e.g. `example.com`):

```powershell
cloudflared tunnel route dns hagstrust app.<your-domain>
cloudflared tunnel route dns hagstrust api.<your-domain>
```

### 0.5 Write the tunnel config

Copy the template and edit:

```powershell
Copy-Item .\deploy\cloudflared\config.example.yml "$env:USERPROFILE\.cloudflared\config.yml"
notepad "$env:USERPROFILE\.cloudflared\config.yml"
```

Fill in:
- `tunnel:` — the UUID from `cloudflared tunnel create`.
- `credentials-file:` — full path to that UUID's JSON file.
- `hostname:` — `app.<your-domain>` and `api.<your-domain>`.

### 0.6 Cloudflare Access — restrict to your email

In <https://one.dash.cloudflare.com> →
**Access → Applications → Add an application → Self-hosted**.

1. Application: `hagstrust-app`. Subdomain `app`, your domain. Save.
2. Add a policy: name `me-only`, Action `Allow`, include `Emails` →
   `your.email@gmail.com`. Save.
3. Repeat for `hagstrust-api`, subdomain `api`. **Important:** the API also
   needs to be Access-gated (otherwise anyone with the URL could hit
   `/v1/ml/audit`). Use the same `Allow my email` policy.

### 0.7 Install cloudflared as a Windows service

From an **elevated** PowerShell:

```powershell
cloudflared service install
```

The service reads the same `config.yml` from `%USERPROFILE%\.cloudflared\`,
restarts automatically, and runs at boot. Confirm:

```powershell
Get-Service cloudflared
```

---

## Stage 1 — Backing services (Postgres + Qdrant)

```powershell
docker compose -f infra\docker-compose.yml up -d
```

Wait ~10 s, then verify:

```powershell
docker compose -f infra\docker-compose.yml ps
# postgres, qdrant, minio, redis should all be Up.
```

The schema in `infra\postgres\001_enterprise_schema.sql` applies automatically
on first start (it's mounted as docker-entrypoint-initdb.d).

---

## Stage 2 — Configure host env

Copy the template and edit with your real domain:

```powershell
Copy-Item .\deploy\.env.deploy.example .\deploy\.env.deploy
notepad .\deploy\.env.deploy
```

Set:
- `HAGSTRUST_CORS_ORIGINS=https://app.<your-domain>`
- `VITE_API_BASE_URL=https://api.<your-domain>`

Then update `frontend/.env.production` with the same `VITE_API_BASE_URL`
(it's baked into the bundle at build time, not at run time):

```powershell
notepad .\frontend\.env.production
```

---

## Stage 3 — Backend + frontend up

From a regular (non-admin) PowerShell, at the repo root:

```powershell
# Terminal 1 — backend
.\deploy\host\start-backend.ps1

# Terminal 2 — frontend
.\deploy\host\start-frontend.ps1
```

`start-frontend.ps1` builds `frontend/dist/` on first run (or any time you
pass `-ForceBuild`).

Verify from the dev box itself:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/v1/health     # 200 / {"status":"ok"}
Invoke-WebRequest http://127.0.0.1:4173/              # 200 / SPA HTML
```

---

## Stage 4 — Phone test (the real deploy verification)

From a phone or laptop NOT on your home Wi-Fi (turn off Wi-Fi → cellular):

1. Open `https://app.<your-domain>`.
2. Cloudflare Access challenges — log in with the allowed email.
3. SPA loads. Click into `#embeddings` → atlas with 2381 dots renders.
4. Click a dot → top-10 nearest neighbours fetch and draw.
5. `#audit` → toggle a channel → recall@K updates within 1 s.
6. `#identify` → pick a match → per-round grid renders.

If any of those fail, see "Troubleshooting" below.

---

## Stage 5 — Survive reboot

From an **elevated** PowerShell:

```powershell
.\deploy\host\install-task-scheduler.ps1
```

This registers `HagstrustBackend` and `HagstrustFrontend` to run at log-on.
Trigger them right now without re-logging in:

```powershell
Start-ScheduledTask -TaskName HagstrustBackend
Start-ScheduledTask -TaskName HagstrustFrontend
```

Restart the host and verify from the phone again — everything should come
back up within ~30 s of log-in.

---

## Troubleshooting

**Cloudflare returns 502 / Bad Gateway.** The local service (uvicorn or vite)
isn't listening yet — `cloudflared` is up but the upstream is dead. Check
`Get-ScheduledTask HagstrustBackend` and the Task History tab, or run the
ps1 directly to see uvicorn's stdout.

**Audit endpoint hangs ~25 s on the first hit.** Expected — that's the lazy
model + tensor load. `start-backend.ps1` fires a warmup POST so the first
*browser* click is instant. If you skipped the warmup, ride out the wait
once and subsequent calls are sub-second.

**Frontend loads but every API call 401s.** Cloudflare Access cookie is
scoped per-hostname. If you added Access on `app.<domain>` but forgot
`api.<domain>`, the API requests get challenged separately and the browser
quietly drops them. Add the API hostname to the same Access application
(or a sibling one with the same policy) and retry in a private window.

**`docker compose up` says port 5432 is in use.** You have a local Postgres
already. Either stop the host service (`Stop-Service postgresql-x64-16`) or
edit the port mapping in `infra/docker-compose.yml` to `5433:5432` and
adjust `HAGSTRUST_DB_URL` in `.env.deploy`.

**`npm run build` complains about missing types after a `git pull`.** Run
`npm install` in `frontend/` once — the lockfile may have moved.

---

## Stopgap: TryCloudflare without a domain

If you don't have a Cloudflare domain yet but want to verify the stack works
end-to-end:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

This prints a `https://<random>.trycloudflare.com` URL with **no Access
policy**. Don't use it for anything sensitive — anyone with the URL hits the
backend. Useful as a 5-minute sanity check while you sort out the domain.

You can do the same for the frontend in a second terminal (`--url
http://127.0.0.1:4173`), then update `VITE_API_BASE_URL` to match the API's
trycloudflare URL and rebuild.

---

## Explicitly out of scope

- Multi-user / team access. Single email policy is the explicit target.
- Production observability. Uvicorn stdout to Task Scheduler history is the
  log story for now.
- HTTPS on the host. Cloudflare terminates TLS; loopback stays HTTP.
- HA / multi-region. Single dev box, single tunnel.
