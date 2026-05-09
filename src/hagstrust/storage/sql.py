from __future__ import annotations

ACCOUNTS_TABLE = "accounts"
BATCHES_TABLE = "batches"
RAW_ARTIFACTS_TABLE = "raw_artifacts"
MATCHES_TABLE = "matches"
MATCH_PARTICIPANTS_TABLE = "match_participants"
FEATURE_SETS_TABLE = "feature_sets"
FINGERPRINTS_TABLE = "fingerprints"

FEATURE_SETS_ACCOUNT_SCOPE_NULL_MATCH_INDEX = (
    "feature_sets_account_scope_null_match_uidx"
)

ACCOUNT_NATURAL_KEY_COLUMNS = (
    "tenant_id",
    "game_key",
    "platform_key",
    "external_user_id",
)
BATCH_NATURAL_KEY_COLUMNS = ("tenant_id", "batch_external_id")
RAW_ARTIFACT_EXTERNAL_KEY_COLUMNS = ("tenant_id", "artifact_external_id")
RAW_ARTIFACT_CONTENT_KEY_COLUMNS = ("tenant_id", "sha256")
MATCH_NATURAL_KEY_COLUMNS = (
    "tenant_id",
    "game_key",
    "platform_key",
    "external_match_id",
)
MATCH_PARTICIPANT_NATURAL_KEY_COLUMNS = ("match_id", "account_id")
FEATURE_SET_NATURAL_KEY_COLUMNS = (
    "account_id",
    "match_id",
    "feature_version",
    "scope",
)
FINGERPRINT_NATURAL_KEY_COLUMNS = ("account_id", "feature_version", "game_key")
