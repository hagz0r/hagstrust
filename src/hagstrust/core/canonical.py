from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class CanonicalEventType(StrEnum):
    POSITION_SAMPLE = "position_sample"
    VIEW_SAMPLE = "view_sample"
    WEAPON_FIRE = "weapon_fire"
    DAMAGE = "damage"
    KILL = "kill"
    DEATH = "death"
    ROUND_START = "round_start"
    ROUND_END = "round_end"
    OBJECTIVE_EVENT = "objective_event"


@dataclass(frozen=True, slots=True)
class CanonicalParticipant:
    tenant_id: str
    game_key: str
    platform_key: str
    match_external_id: str
    external_user_id: str
    display_name: str | None = None
    team: str | None = None
    rank_system: str | None = None
    rank_value: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def account_key(self) -> str:
        return (
            f"{self.tenant_id}:{self.game_key}:"
            f"{self.platform_key}:{self.external_user_id}"
        )


@dataclass(frozen=True, slots=True)
class CanonicalEvent:
    tenant_id: str
    game_key: str
    platform_key: str
    match_external_id: str
    event_type: str
    round_or_phase: str | None = None
    timestamp_ms: int | None = None
    tick: int | None = None
    actor_external_user_id: str | None = None
    target_external_user_id: str | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    yaw: float | None = None
    pitch: float | None = None
    weapon: str | None = None
    value: float | None = None
    side: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "game_key": self.game_key,
            "platform_key": self.platform_key,
            "match_external_id": self.match_external_id,
            "round_or_phase": self.round_or_phase,
            "timestamp_ms": self.timestamp_ms,
            "tick": self.tick,
            "event_type": self.event_type,
            "actor_external_user_id": self.actor_external_user_id,
            "target_external_user_id": self.target_external_user_id,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "yaw": self.yaw,
            "pitch": self.pitch,
            "weapon": self.weapon,
            "value": self.value,
            "side": self.side,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class CanonicalMatchBundle:
    tenant_id: str
    game_key: str
    platform_key: str
    match_external_id: str
    participants: tuple[CanonicalParticipant, ...]
    events: tuple[CanonicalEvent, ...]
    source_artifact_ids: tuple[str, ...]
    adapter_version: str
    completeness_score: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def event_records(self) -> list[dict[str, Any]]:
        return [event.to_record() for event in self.events]
