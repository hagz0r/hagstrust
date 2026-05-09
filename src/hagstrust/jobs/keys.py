"""Shared helpers for computing Qdrant collection names and point IDs.

Both the runner (when writing) and the similarity API (when reading) need
identical naming, so it lives in one place.
"""

from __future__ import annotations

import hashlib
import uuid

PER_MATCH_COLLECTION_SUFFIX = "__per_match"


def to_qdrant_id(*parts: str) -> str:
    """Build a deterministic Qdrant-compatible UUID from arbitrary string parts."""
    raw = "|".join(parts).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return str(uuid.UUID(digest[:32]))


def _safe(value: str) -> str:
    return value.replace(".", "_").replace(":", "_").replace("/", "_").lower()


def aggregated_collection_name(game_key: str, feature_version: str) -> str:
    fv = _safe(feature_version)
    if game_key == "universal":
        return f"universal_traits__{fv}"
    return f"game_fingerprints__{_safe(game_key)}__{fv}"


def per_match_collection_name(game_key: str, feature_version: str) -> str:
    return aggregated_collection_name(game_key, feature_version) + PER_MATCH_COLLECTION_SUFFIX


def aggregated_point_id(
    tenant_id: str,
    game_key: str,
    platform_key: str,
    external_user_id: str,
    feature_version: str,
) -> str:
    return to_qdrant_id(
        tenant_id, game_key, platform_key, external_user_id, feature_version
    )


def per_match_point_id(account_id: str, match_id: str, feature_version: str) -> str:
    return to_qdrant_id(account_id, match_id, feature_version)
