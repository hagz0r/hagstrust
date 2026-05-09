# Agent Coordination

## Active Workstreams

Hagstrust is split into independent implementation slices so parallel work can
land without redefining shared contracts.

## Ownership Boundaries

### Storage/DB

Owns:

- `src/hagstrust/storage/**`
- `tests/test_storage_*.py`
- `infra/postgres/**` when schema alignment is required

Must not redefine core identity, manifest, feature, or vector contracts.

### Vector/Qdrant

Owns:

- `src/hagstrust/vector/**`
- `tests/test_vector_*.py`

Must preserve existing collection naming, point ids, payload routing fields, and
global-network filter semantics.

### Worker Pipeline

Owns:

- `src/hagstrust/ingestion/**`
- `src/hagstrust/worker/**`
- `tests/test_ingestion_*.py`
- `tests/test_worker_*.py`

Must depend on adapter/vector/storage protocols rather than concrete services.

### API

Owns:

- `src/hagstrust/api/**`
- `tests/test_api_*.py`

FastAPI remains optional. Unit tests must not require the web runtime dependency.

### Frontend

Owns:

- `frontend/**`

The dashboard consumes typed API-shaped data. It must keep an enterprise review
console layout, not a marketing page.

## Shared Checks

Backend:

```powershell
$env:PYTHONPATH='src'; uv run python -m unittest discover -s tests
$env:PYTHONPATH='src'; uv run python -m compileall -q src\hagstrust tests
```

Frontend:

```powershell
cd frontend
npm run build
```

## Commit Policy

Each completed workstream should land as an atomic commit. Do not include
pre-existing unrelated worktree changes in enterprise commits.
