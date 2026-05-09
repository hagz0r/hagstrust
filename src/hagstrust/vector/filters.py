from __future__ import annotations

from typing import Any


def _match_value(key: str, value: str) -> dict[str, Any]:
    return {"key": key, "match": {"value": value}}


def _match_any(key: str, values: tuple[str, ...]) -> dict[str, Any]:
    return {"key": key, "match": {"any": list(values)}}


def same_game_filter(
    tenant_id: str,
    game_key: str,
    exclude_external_user_id: str | None = None,
) -> dict[str, Any]:
    filters: dict[str, Any] = {
        "must": [
            _match_value("tenant_id", tenant_id),
            _match_value("game_key", game_key),
        ]
    }
    if exclude_external_user_id:
        filters["must_not"] = [
            _match_value("external_user_id", exclude_external_user_id)
        ]
    return filters


def global_network_filter(
    opted_in_tenant_ids: tuple[str, ...],
    game_keys: tuple[str, ...] = (),
    exclude_account_key: tuple[str, str, str, str] | None = None,
) -> dict[str, Any]:
    if not opted_in_tenant_ids:
        raise ValueError("at least one opted-in tenant id is required")

    must = [_match_any("tenant_id", opted_in_tenant_ids)]
    if game_keys:
        must.append(_match_any("game_key", game_keys))

    filters: dict[str, Any] = {"must": must}
    if exclude_account_key:
        tenant_id, game_key, platform_key, external_user_id = exclude_account_key
        filters["must_not"] = [
            {
                "must": [
                    _match_value("tenant_id", tenant_id),
                    _match_value("game_key", game_key),
                    _match_value("platform_key", platform_key),
                    _match_value("external_user_id", external_user_id),
                ]
            }
        ]
    return filters
