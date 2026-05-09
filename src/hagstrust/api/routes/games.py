"""Game catalogue endpoint: lists adapters registered with the runner."""

from __future__ import annotations

from fastapi import APIRouter, Request

from hagstrust.adapters.base import AdapterRegistry

router = APIRouter(prefix="/v1/games", tags=["games"])


@router.get("")
async def list_games(request: Request) -> dict:
    registry: AdapterRegistry = request.app.state.registry
    games = []
    for adapter in registry.list_adapters():
        capabilities = adapter.capabilities
        games.append(
            {
                "game_key": adapter.game_key,
                "display_name": capabilities.display_name or adapter.game_key,
                "adapter_version": adapter.adapter_version,
                "feature_version": adapter.feature_version,
                "accepted_extensions": list(capabilities.accepted_extensions),
                "supported_artifact_types": list(capabilities.supported_artifact_types),
                "emits_universal_traits": capabilities.emits_universal_traits,
            }
        )
    return {"games": games, "count": len(games)}
