# Hagstrust Enterprise Architecture

## Product Goal

Hagstrust is an enterprise player-intelligence platform for game studios and
competitive platforms. Partners send batch artifacts, such as demos, replays, or
telemetry exports. Hagstrust builds behavioral fingerprints and returns
review-ready linked-account candidates and cross-game rank-placement signals.

The first production target is managed SaaS with a server-side partner SDK.

## Integration Model

1. Partner creates a batch manifest.
2. Partner uploads artifacts through SDK-managed upload sessions.
3. Hagstrust validates the manifest and stores raw artifacts.
4. A game adapter parses artifacts into canonical events.
5. Feature service builds versioned player features.
6. Fingerprint service writes game-specific and universal vectors.
7. Similarity service returns linked-account candidates.
8. Partner review tools consume the API or dashboard.

## Work Breakdown

### Step 1: Core Contracts

- Batch manifest contract.
- Canonical event and match bundle contract.
- Feature spec and vectorization contract.
- Identity graph candidate contract.
- Adapter protocol.

Status: implemented in `src/hagstrust/core` and `src/hagstrust/adapters/base.py`.

### Step 2: CS2 Adapter

- Wrap the existing awpy parser.
- Emit canonical kill, shot, position, and view events.
- Build CS2 v1 player-match features.
- Build game-specific and universal fingerprint vectors.

Status: implemented in `src/hagstrust/adapters/cs2`.

### Step 3: Ingest/API Contracts

- Batch processing plan.
- Workflow stages.
- API-facing response contracts.
- Validation-first batch routing.

Status: implemented in `src/hagstrust/ingestion` and `src/hagstrust/api`.

### Step 4: Storage and Workers

- PostgreSQL schema for tenants, accounts, matches, features, and cases.
- S3-compatible object storage layout for raw and canonical parquet.
- Qdrant collections for game-specific and universal fingerprints.
- Durable worker pipeline contracts.

Status: storage contracts are implemented in `src/hagstrust/storage`.
The first Postgres DDL and local dependency stack are in `infra/`.

### Step 5: Similarity and Review

- Qdrant nearest-neighbor search.
- Same-game linked-account candidates.
- Opt-in global network search.
- Evidence generation.
- Optional customer feedback loop.

Status: vector index contracts are implemented in `src/hagstrust/vector`.
Similarity scoring and vector-search candidate interpretation are implemented
in `src/hagstrust/similarity`.

### Step 6: Dashboard

- Batch status page.
- Account profile page.
- Linked candidates page.
- Cross-game rank-placement page.
- Feedback and case review page.

Status: a first React/Vite dashboard shell is implemented in `frontend/`.

## Parallel Agent Ownership

After the contracts in steps 1-3 are stable, implementation can be split:

- Platform agent: DB schema, tenants, auth, audit.
- SDK/ingest agent: upload sessions, manifest submit, idempotency.
- Adapter agent: CS2 adapter hardening and future game adapter harness.
- Features agent: feature extraction, fingerprint normalization, model versions.
- Similarity agent: Qdrant indexing, candidates, evidence.
- Dashboard agent: enterprise review UI.

No agent should redefine manifest, canonical event, feature vector, or account
identity contracts. Those are shared platform contracts.
