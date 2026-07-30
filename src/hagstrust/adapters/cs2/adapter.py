from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Mapping

import pandas as pd

from hagstrust.adapters.base import AdapterCapabilities, RawArtifact
from hagstrust.core.canonical import (
    CanonicalEvent,
    CanonicalEventType,
    CanonicalMatchBundle,
    CanonicalParticipant,
)
from hagstrust.core.manifest import BatchManifest
from hagstrust.core.validation import ValidationResult

PLAYER_PROPS = [
    "X",
    "Y",
    "Z",
    "velocity",
    "velocity_X",
    "velocity_Y",
    "velocity_Z",
    "yaw",
    "pitch",
    "eye_yaw",
    "eye_pitch",
    "health",
    "armor_value",
]

def _first_existing_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    for column in candidates:
        if column in df.columns:
            return column
    return None


def _value(row: pd.Series, candidates: list[str]) -> Any:
    for column in candidates:
        if column in row and pd.notna(row[column]):
            return row[column]
    return None


def _existing(frame: pd.DataFrame, candidates: list[str]) -> list[str]:
    """Subset of `candidates` that are actually columns of `frame`, in order."""
    return [c for c in candidates if c in frame.columns]


def _first_notna(row: Any, columns: list[str]) -> Any:
    """First non-NA attribute among `columns` on an itertuples row.

    Equivalent to `_value` but for a namedtuple yielded by
    DataFrame.itertuples(index=False) â€” ~20x faster than building a
    pd.Series per row via iterrows.
    """
    for column in columns:
        value = getattr(row, column, None)
        if value is not None and pd.notna(value):
            return value
    return None


def _clean_id(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    try:
        return str(int(value))
    except Exception:
        text = str(value).strip()
        return text or None


def _numeric(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    try:
        return float(value)
    except Exception:
        return None


def _int_value(value: Any) -> int | None:
    numeric = _numeric(value)
    if numeric is None:
        return None
    return int(numeric)


def _timestamp_ms_from_tick(tick: int | None, tickrate: int) -> int | None:
    if tick is None:
        return None
    return int((tick / max(tickrate, 1)) * 1000)


def _weapon_kind(weapon: str | None) -> str:
    text = (weapon or "").lower().replace("weapon_", "")
    if any(hint in text for hint in SNIPER_WEAPON_HINTS):
        return "sniper"
    if any(hint in text for hint in PISTOL_WEAPON_HINTS):
        return "pistol"
    if any(hint in text for hint in RIFLE_WEAPON_HINTS):
        return "rifle"
    return "other"


def _safe_ratio(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return float(numerator) / float(denominator)


def _clamp01(value: float) -> float:
    if math.isnan(value):
        return 0.0
    return max(0.0, min(1.0, value))


def _normalize_side(value: Any) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip().lower()
    if not text:
        return None
    if text in {"ct", "counter-terrorist", "counter_terrorist", "counterterrorist"}:
        return "ct"
    if text in {"t", "terrorist"}:
        return "t"
    return None


def _euclidean(
    a: tuple[float | None, float | None, float | None],
    b: tuple[float | None, float | None, float | None],
) -> float | None:
    if any(v is None for v in a) or any(v is None for v in b):
        return None
    dx = float(a[0]) - float(b[0])  # type: ignore[arg-type]
    dy = float(a[1]) - float(b[1])  # type: ignore[arg-type]
    dz = float(a[2]) - float(b[2])  # type: ignore[arg-type]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


@dataclass(slots=True)

class CS2Adapter:
    adapter_version: str = "cs2_adapter.v1"
    game_key: str = "cs2"
    feature_version: str = "cs2.parse.v1"
    capabilities: AdapterCapabilities = AdapterCapabilities(
        supports_batch_artifacts=True,
        supports_lazy_fetch=False,
        supported_artifact_types=("demo",),
        emits_canonical_events=True,
        emits_universal_traits=True,
        accepted_extensions=(".dem",),
        display_name="Counter-Strike 2",
    )

    def validate_manifest(self, manifest: BatchManifest) -> ValidationResult:
        result = manifest.validate()
        if manifest.game_key != self.game_key:
            result.add_error("game_key", "CS2Adapter only accepts game_key='cs2'")
        for index, artifact in enumerate(manifest.artifacts):
            if artifact.artifact_type not in self.capabilities.supported_artifact_types:
                result.add_error(
                    f"artifacts[{index}].artifact_type",
                    "CS2Adapter currently accepts only demo artifacts",
                )
        return result

    def parse_artifact(self, artifact: RawArtifact) -> CanonicalMatchBundle:
        if artifact.game_key != self.game_key:
            raise ValueError(f"CS2Adapter cannot parse game_key={artifact.game_key!r}")
        if artifact.artifact_type != "demo":
            raise ValueError("CS2Adapter currently parses only demo artifacts")

        from utils.awpy_adapter import parse_demo_with_awpy

        parsed = parse_demo_with_awpy(
            demo_path=artifact.local_path,
            parse_ticks=True,
            tick_player_props=PLAYER_PROPS,
            events=None,
            verbose=False,
        )
        tickrate = int(
            parsed.header.get("tick_rate") or parsed.header.get("tickRate") or 128
        )
        participants = self._participants_from_frames(
            artifact=artifact,
            kills=parsed.kills,
            shots=parsed.shots,
            ticks=parsed.ticks,
        )
        events = self._events_from_frames(
            artifact=artifact,
            tickrate=tickrate,
            kills=parsed.kills,
            shots=parsed.shots,
            ticks=parsed.ticks,
            damages=parsed.damages,
        )
        completeness_score = self._completeness_score(events)
        return CanonicalMatchBundle(
            tenant_id=artifact.tenant_id,
            game_key=artifact.game_key,
            platform_key=artifact.platform_key,
            match_external_id=artifact.match_external_id,
            participants=tuple(participants),
            events=tuple(events),
            source_artifact_ids=(artifact.artifact_external_id,),
            adapter_version=self.adapter_version,
            completeness_score=completeness_score,
            metadata={
                "map_name": parsed.header.get("map_name")
                or parsed.header.get("mapName"),
                "total_rounds": self._round_count(parsed.rounds),
                "source_path": str(artifact.local_path),
            },
        )


    def _participants_from_frames(
        self,
        artifact: RawArtifact,
        kills: pd.DataFrame,
        shots: pd.DataFrame,
        ticks: pd.DataFrame,
    ) -> list[CanonicalParticipant]:
        players: dict[str, dict[str, Any]] = {}

        def add(
            external_user_id: Any, display_name: Any = None, team: Any = None
        ) -> None:
            player_id = _clean_id(external_user_id) or _clean_id(display_name)
            if not player_id:
                return
            players.setdefault(player_id, {})
            if display_name is not None and pd.notna(display_name):
                players[player_id]["display_name"] = str(display_name)
            if team is not None and pd.notna(team):
                players[player_id]["team"] = str(team)

        # ticks has millions of rows but only ~10-40 unique
        # (steamid, name, side) combos. Deduplicate first so we iterate
        # tens of rows, not millions. The original code walked every tick
        # row with last-write-wins; the player *set* and display names are
        # identical after dedupe (a player's nick is constant within a
        # match). The recorded `team` is non-load-bearing metadata (it does
        # not feed the fingerprint vector).
        def _add_from_frame(
            frame: pd.DataFrame,
            id_cols: list[str],
            name_cols: list[str],
            team_cols: list[str],
        ) -> None:
            if frame.empty:
                return
            cols = _existing(frame, id_cols + name_cols + team_cols)
            if not cols:
                return
            unique = frame[cols].drop_duplicates()
            id_present = _existing(frame, id_cols)
            name_present = _existing(frame, name_cols)
            team_present = _existing(frame, team_cols)
            for row in unique.itertuples(index=False):
                add(
                    _first_notna(row, id_present),
                    _first_notna(row, name_present),
                    _first_notna(row, team_present),
                )

        _add_from_frame(
            ticks,
            ["steamid", "player_steamid"],
            ["name", "player_name"],
            ["team_name", "team", "side"],
        )
        # kills: two participants per row (attacker + victim). Small frame,
        # iterate directly but dedupe to keep it cheap.
        if not kills.empty:
            kcols = _existing(
                kills,
                ["attacker_steamid", "attacker_name", "victim_steamid", "victim_name"],
            )
            if kcols:
                a_id = _existing(kills, ["attacker_steamid"])
                a_name = _existing(kills, ["attacker_name"])
                v_id = _existing(kills, ["victim_steamid"])
                v_name = _existing(kills, ["victim_name"])
                for row in kills[kcols].drop_duplicates().itertuples(index=False):
                    add(_first_notna(row, a_id), _first_notna(row, a_name))
                    add(_first_notna(row, v_id), _first_notna(row, v_name))
        _add_from_frame(
            shots,
            ["player_steamid", "steamid", "shooter_steamid"],
            ["player_name", "name", "shooter_name"],
            ["team_name", "team", "side"],
        )

        return [
            CanonicalParticipant(
                tenant_id=artifact.tenant_id,
                game_key=artifact.game_key,
                platform_key=artifact.platform_key,
                match_external_id=artifact.match_external_id,
                external_user_id=player_id,
                display_name=details.get("display_name"),
                team=details.get("team"),
            )
            for player_id, details in sorted(players.items())
        ]

    def _events_from_frames(
        self,
        artifact: RawArtifact,
        tickrate: int,
        kills: pd.DataFrame,
        shots: pd.DataFrame,
        ticks: pd.DataFrame,
        damages: pd.DataFrame,
    ) -> list[CanonicalEvent]:
        events: list[CanonicalEvent] = []
        events.extend(self._kill_events(artifact, tickrate, kills))
        events.extend(self._shot_events(artifact, tickrate, shots))
        events.extend(self._damage_events(artifact, tickrate, damages))
        events.extend(self._tick_events(artifact, tickrate, ticks))
        return events

    def _kill_events(
        self, artifact: RawArtifact, tickrate: int, kills: pd.DataFrame
    ) -> list[CanonicalEvent]:
        if kills.empty:
            return []
        events: list[CanonicalEvent] = []
        for _, row in kills.iterrows():
            tick = _int_value(_value(row, ["tick"]))
            attacker_x = _numeric(_value(row, ["attacker_X", "attacker_x"]))
            attacker_y = _numeric(_value(row, ["attacker_Y", "attacker_y"]))
            attacker_z = _numeric(_value(row, ["attacker_Z", "attacker_z"]))
            victim_x = _numeric(_value(row, ["victim_X", "victim_x"]))
            victim_y = _numeric(_value(row, ["victim_Y", "victim_y"]))
            victim_z = _numeric(_value(row, ["victim_Z", "victim_z"]))
            metadata: dict[str, Any] = {
                "is_headshot": bool(_value(row, ["is_headshot", "headshot"]))
            }
            if victim_x is not None:
                metadata["victim_x"] = victim_x
            if victim_y is not None:
                metadata["victim_y"] = victim_y
            if victim_z is not None:
                metadata["victim_z"] = victim_z
            events.append(
                CanonicalEvent(
                    tenant_id=artifact.tenant_id,
                    game_key=artifact.game_key,
                    platform_key=artifact.platform_key,
                    match_external_id=artifact.match_external_id,
                    event_type=CanonicalEventType.KILL,
                    round_or_phase=str(_value(row, ["round_num", "roundNum", "round"])),
                    timestamp_ms=_timestamp_ms_from_tick(tick, tickrate),
                    tick=tick,
                    actor_external_user_id=_clean_id(
                        _value(row, ["attacker_steamid", "attacker_name"])
                    ),
                    target_external_user_id=_clean_id(
                        _value(row, ["victim_steamid", "victim_name"])
                    ),
                    weapon=_value(row, ["weapon", "weapon_name", "weaponName"]),
                    x=attacker_x,
                    y=attacker_y,
                    z=attacker_z,
                    side=_normalize_side(_value(row, ["attacker_side"])),
                    metadata=metadata,
                )
            )
        return events

    def _damage_events(
        self, artifact: RawArtifact, tickrate: int, damages: pd.DataFrame
    ) -> list[CanonicalEvent]:
        if damages.empty:
            return []
        events: list[CanonicalEvent] = []
        for _, row in damages.iterrows():
            tick = _int_value(_value(row, ["tick"]))
            events.append(
                CanonicalEvent(
                    tenant_id=artifact.tenant_id,
                    game_key=artifact.game_key,
                    platform_key=artifact.platform_key,
                    match_external_id=artifact.match_external_id,
                    event_type=CanonicalEventType.DAMAGE,
                    round_or_phase=str(_value(row, ["round_num", "roundNum", "round"])),
                    timestamp_ms=_timestamp_ms_from_tick(tick, tickrate),
                    tick=tick,
                    actor_external_user_id=_clean_id(
                        _value(row, ["attacker_steamid", "attacker_name"])
                    ),
                    target_external_user_id=_clean_id(
                        _value(row, ["victim_steamid", "victim_name"])
                    ),
                    weapon=_value(row, ["weapon", "weapon_name", "weaponName"]),
                    value=_numeric(_value(row, ["dmg_health", "dmg_health_real"])),
                    metadata={
                        "hitgroup": _value(row, ["hitgroup"]),
                    },
                )
            )
        return events

    def _shot_events(
        self, artifact: RawArtifact, tickrate: int, shots: pd.DataFrame
    ) -> list[CanonicalEvent]:
        if shots.empty:
            return []
        events: list[CanonicalEvent] = []
        for _, row in shots.iterrows():
            tick = _int_value(_value(row, ["tick"]))
            events.append(
                CanonicalEvent(
                    tenant_id=artifact.tenant_id,
                    game_key=artifact.game_key,
                    platform_key=artifact.platform_key,
                    match_external_id=artifact.match_external_id,
                    event_type=CanonicalEventType.WEAPON_FIRE,
                    round_or_phase=str(_value(row, ["round_num", "roundNum", "round"])),
                    timestamp_ms=_timestamp_ms_from_tick(tick, tickrate),
                    tick=tick,
                    actor_external_user_id=_clean_id(
                        _value(
                            row,
                            [
                                "player_steamid",
                                "steamid",
                                "shooter_steamid",
                                "player_name",
                                "name",
                                "shooter_name",
                            ],
                        )
                    ),
                    weapon=_value(row, ["weapon", "weapon_name", "weaponName"]),
                    side=_normalize_side(_value(row, ["player_side", "side"])),
                )
            )
        return events

    def _tick_events(
        self, artifact: RawArtifact, tickrate: int, ticks: pd.DataFrame
    ) -> list[CanonicalEvent]:
        if ticks.empty:
            return []
        events: list[CanonicalEvent] = []
        yaw_col = _first_existing_column(ticks, ["yaw", "eye_yaw", "view_yaw"])
        pitch_col = _first_existing_column(ticks, ["pitch", "eye_pitch", "view_pitch"])
        # Resolve candidate columns ONCE instead of per-row. iterrows builds
        # a pd.Series per row (~10k rows/s); itertuples yields a lightweight
        # namedtuple (~200k rows/s) â€” 20x on the 2M-row tick frame. Output is
        # identical: same CanonicalEvent objects in the same order.
        tick_cols = _existing(ticks, ["tick"])
        id_cols = _existing(ticks, ["steamid", "player_steamid", "name", "player_name"])
        x_cols = _existing(ticks, ["X", "x"])
        y_cols = _existing(ticks, ["Y", "y"])
        z_cols = _existing(ticks, ["Z", "z"])
        side_cols = _existing(ticks, ["side", "team_name", "team"])
        round_cols = _existing(ticks, ["round_num", "roundNum", "round"])
        vel_cols = _existing(ticks, ["velocity", "speed"])
        for row in ticks.itertuples(index=False):
            tick = _int_value(_first_notna(row, tick_cols))
            player_id = _clean_id(_first_notna(row, id_cols))
            if not player_id:
                continue
            x = _numeric(_first_notna(row, x_cols))
            y = _numeric(_first_notna(row, y_cols))
            z = _numeric(_first_notna(row, z_cols))
            side_value = _normalize_side(_first_notna(row, side_cols))
            round_or_phase = str(_first_notna(row, round_cols))
            if x is not None and y is not None and z is not None:
                velocity = _numeric(_first_notna(row, vel_cols))
                events.append(
                    CanonicalEvent(
                        tenant_id=artifact.tenant_id,
                        game_key=artifact.game_key,
                        platform_key=artifact.platform_key,
                        match_external_id=artifact.match_external_id,
                        event_type=CanonicalEventType.POSITION_SAMPLE,
                        round_or_phase=round_or_phase,
                        timestamp_ms=_timestamp_ms_from_tick(tick, tickrate),
                        tick=tick,
                        actor_external_user_id=player_id,
                        x=x,
                        y=y,
                        z=z,
                        value=velocity,
                        side=side_value,
                    )
                )
            if yaw_col and pitch_col:
                yaw = _numeric(getattr(row, yaw_col, None))
                pitch = _numeric(getattr(row, pitch_col, None))
                if yaw is not None and pitch is not None:
                    events.append(
                        CanonicalEvent(
                            tenant_id=artifact.tenant_id,
                            game_key=artifact.game_key,
                            platform_key=artifact.platform_key,
                            match_external_id=artifact.match_external_id,
                            event_type=CanonicalEventType.VIEW_SAMPLE,
                            round_or_phase=round_or_phase,
                            timestamp_ms=_timestamp_ms_from_tick(tick, tickrate),
                            tick=tick,
                            actor_external_user_id=player_id,
                            yaw=yaw,
                            pitch=pitch,
                        )
                    )
        return events

    def _round_count(self, rounds: pd.DataFrame) -> int:
        if rounds.empty:
            return 0
        round_col = _first_existing_column(rounds, ["round_num", "roundNum", "round"])
        if round_col is None:
            return len(rounds)
        return int(rounds[round_col].nunique())

    def _completeness_score(self, events: list[CanonicalEvent]) -> float:
        if not events:
            return 0.0
        event_types = {event.event_type for event in events}
        components = [
            CanonicalEventType.KILL in event_types,
            CanonicalEventType.WEAPON_FIRE in event_types,
            CanonicalEventType.POSITION_SAMPLE in event_types,
            CanonicalEventType.VIEW_SAMPLE in event_types,
        ]
        return sum(1 for present in components if present) / len(components)

