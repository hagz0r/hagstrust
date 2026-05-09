from __future__ import annotations

import re

_UNSAFE_KEY_PART_RE = re.compile(r"[^A-Za-z0-9._=-]+")


def sanitize_key_part(value: str) -> str:
    text = str(value).strip()
    text = _UNSAFE_KEY_PART_RE.sub("_", text)
    text = text.strip("._/")
    if not text:
        raise ValueError("object storage key part cannot be empty")
    return text


def raw_artifact_key(
    tenant_id: str,
    game_key: str,
    artifact_id: str,
    filename: str = "original",
) -> str:
    return "/".join(
        [
            "raw",
            sanitize_key_part(tenant_id),
            sanitize_key_part(game_key),
            sanitize_key_part(artifact_id),
            sanitize_key_part(filename),
        ]
    )


def canonical_events_key(
    tenant_id: str,
    game_key: str,
    match_id: str,
    filename: str = "events.parquet",
) -> str:
    return "/".join(
        [
            "canonical",
            sanitize_key_part(tenant_id),
            sanitize_key_part(game_key),
            sanitize_key_part(match_id),
            sanitize_key_part(filename),
        ]
    )


def feature_export_key(
    tenant_id: str,
    game_key: str,
    feature_version: str,
    scope: str,
    filename: str,
) -> str:
    return "/".join(
        [
            "features",
            sanitize_key_part(tenant_id),
            sanitize_key_part(game_key),
            sanitize_key_part(feature_version),
            sanitize_key_part(scope),
            sanitize_key_part(filename),
        ]
    )
