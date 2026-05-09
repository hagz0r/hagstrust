CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS tenants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  slug TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  opt_in_global_network BOOLEAN NOT NULL DEFAULT FALSE,
  raw_retention_days INTEGER NOT NULL DEFAULT 90,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS games (
  key TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  adapter_version TEXT NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS platforms (
  key TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS integrations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  game_key TEXT NOT NULL REFERENCES games(key),
  platform_key TEXT NOT NULL REFERENCES platforms(key),
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, game_key, platform_key)
);

CREATE TABLE IF NOT EXISTS accounts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  game_key TEXT NOT NULL REFERENCES games(key),
  platform_key TEXT NOT NULL REFERENCES platforms(key),
  external_user_id TEXT NOT NULL,
  canonical_name TEXT,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, game_key, platform_key, external_user_id)
);

CREATE TABLE IF NOT EXISTS account_aliases (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id UUID NOT NULL REFERENCES accounts(id),
  alias TEXT NOT NULL,
  first_seen_at TIMESTAMPTZ,
  last_seen_at TIMESTAMPTZ,
  UNIQUE (account_id, alias)
);

CREATE TABLE IF NOT EXISTS batches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  game_key TEXT NOT NULL REFERENCES games(key),
  platform_key TEXT NOT NULL REFERENCES platforms(key),
  batch_external_id TEXT NOT NULL,
  status TEXT NOT NULL,
  artifact_count INTEGER NOT NULL DEFAULT 0,
  period_start TIMESTAMPTZ,
  period_end TIMESTAMPTZ,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, batch_external_id)
);

CREATE TABLE IF NOT EXISTS raw_artifacts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  game_key TEXT NOT NULL REFERENCES games(key),
  platform_key TEXT NOT NULL REFERENCES platforms(key),
  batch_id UUID NOT NULL REFERENCES batches(id),
  artifact_external_id TEXT NOT NULL,
  artifact_type TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  object_key TEXT NOT NULL,
  status TEXT NOT NULL,
  match_external_id TEXT,
  expires_at TIMESTAMPTZ,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, artifact_external_id),
  UNIQUE (tenant_id, sha256)
);

CREATE TABLE IF NOT EXISTS matches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  game_key TEXT NOT NULL REFERENCES games(key),
  platform_key TEXT NOT NULL REFERENCES platforms(key),
  external_match_id TEXT NOT NULL,
  map_name TEXT,
  started_at TIMESTAMPTZ,
  duration_seconds INTEGER,
  canonical_events_object_key TEXT,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, game_key, platform_key, external_match_id)
);

CREATE TABLE IF NOT EXISTS match_participants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  match_id UUID NOT NULL REFERENCES matches(id),
  account_id UUID NOT NULL REFERENCES accounts(id),
  team_name TEXT,
  rounds_played INTEGER,
  side_history JSONB NOT NULL DEFAULT '[]',
  metadata JSONB NOT NULL DEFAULT '{}',
  UNIQUE (match_id, account_id)
);

CREATE TABLE IF NOT EXISTS feature_sets (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  game_key TEXT NOT NULL REFERENCES games(key),
  platform_key TEXT NOT NULL REFERENCES platforms(key),
  account_id UUID NOT NULL REFERENCES accounts(id),
  match_id UUID REFERENCES matches(id),
  feature_version TEXT NOT NULL,
  scope TEXT NOT NULL,
  values JSONB NOT NULL,
  completeness_score DOUBLE PRECISION NOT NULL DEFAULT 1.0,
  sample_count INTEGER NOT NULL DEFAULT 0,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (account_id, match_id, feature_version, scope)
);

CREATE TABLE IF NOT EXISTS fingerprints (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  game_key TEXT NOT NULL,
  platform_key TEXT NOT NULL,
  account_id UUID NOT NULL REFERENCES accounts(id),
  feature_version TEXT NOT NULL,
  qdrant_collection TEXT NOT NULL,
  qdrant_point_id TEXT NOT NULL,
  vector_checksum TEXT NOT NULL,
  sample_count INTEGER NOT NULL,
  completeness_score DOUBLE PRECISION NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (account_id, feature_version, game_key)
);

CREATE TABLE IF NOT EXISTS global_player_clusters (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS global_account_nodes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  account_id UUID NOT NULL REFERENCES accounts(id),
  cluster_id UUID REFERENCES global_player_clusters(id),
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, account_id)
);

CREATE TABLE IF NOT EXISTS account_link_edges (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_account_id UUID NOT NULL REFERENCES accounts(id),
  candidate_account_id UUID NOT NULL REFERENCES accounts(id),
  similarity_score DOUBLE PRECISION NOT NULL,
  link_confidence DOUBLE PRECISION NOT NULL,
  model_version TEXT NOT NULL,
  evidence JSONB NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'open',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (source_account_id, candidate_account_id, model_version)
);

CREATE TABLE IF NOT EXISTS processing_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  batch_id UUID REFERENCES batches(id),
  job_type TEXT NOT NULL,
  status TEXT NOT NULL,
  input_payload JSONB NOT NULL,
  error TEXT,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS feedback_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  link_edge_id UUID REFERENCES account_link_edges(id),
  decision TEXT NOT NULL,
  moderator_external_id TEXT,
  notes TEXT,
  metadata JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS accounts_external_lookup_idx
  ON accounts (tenant_id, game_key, platform_key, external_user_id);

CREATE INDEX IF NOT EXISTS matches_external_lookup_idx
  ON matches (tenant_id, game_key, platform_key, external_match_id);

CREATE INDEX IF NOT EXISTS feature_sets_account_version_idx
  ON feature_sets (account_id, feature_version, scope);

CREATE UNIQUE INDEX IF NOT EXISTS feature_sets_account_scope_null_match_uidx
  ON feature_sets (account_id, feature_version, scope)
  WHERE match_id IS NULL;

CREATE INDEX IF NOT EXISTS fingerprints_collection_idx
  ON fingerprints (qdrant_collection, feature_version);

CREATE INDEX IF NOT EXISTS account_link_edges_review_idx
  ON account_link_edges (status, link_confidence DESC);
