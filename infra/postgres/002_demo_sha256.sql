-- Add demo_sha256 column to the matches table.
-- Nullable: legacy rows won't have it; backfill via the runner once wired in.
-- Idempotent: the IF NOT EXISTS guard prevents errors on re-runs.

ALTER TABLE matches
  ADD COLUMN IF NOT EXISTS demo_sha256 TEXT;

CREATE INDEX IF NOT EXISTS matches_demo_sha256_idx
  ON matches (demo_sha256);
