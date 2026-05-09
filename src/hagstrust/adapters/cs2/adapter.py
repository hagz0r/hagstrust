from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import pandas as pd

from hagstrust.adapters.base import AdapterCapabilities, RawArtifact
from hagstrust.adapters.cs2.features import (
    CS2_FEATURE_SPEC_V1,
    PISTOL_WEAPON_HINTS,
    RIFLE_WEAPON_HINTS,
    SNIPER_WEAPON_HINTS,
)
from hagstrust.core.canonical import (
    CanonicalEvent,
    CanonicalEventType,
    CanonicalMatchBundle,
    CanonicalParticipant,
)
from hagstrust.core.features import (
    FeatureScope,
    FeatureSet,
    FingerprintVector,
    UNIVERSAL_TRAITS_V1,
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


@dataclass(slots=True)
class CS2Adapter:
    adapter_version: str = "cs2_adapter.v1"
    game_key: str = "cs2"
    feature_version: str = CS2_FEATURE_SPEC_V1.feature_version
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
        tickrate = int(parsed.header.get("tick_rate") or parsed.header.get("tickRate") or 128)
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
                "map_name": parsed.header.get("map_name") or parsed.header.get("mapName"),
                "total_rounds": self._round_count(parsed.rounds),
                "source_path": str(artifact.local_path),
            },
        )

    def extract_features(self, bundle: CanonicalMatchBundle) -> list[FeatureSet]:
        total_rounds = int(bundle.metadata.get("total_rounds") or 0)
        if total_rounds <= 0:
            rounds = {
                event.round_or_phase
                for event in bundle.events
                if event.round_or_phase is not None
            }
            total_rounds = max(len(rounds), 1)

        events_by_actor: dict[str, list[CanonicalEvent]] = defaultdict(list)
        deaths_by_target: dict[str, int] = defaultdict(int)
        for event in bundle.events:
            if event.actor_external_user_id:
                events_by_actor[event.actor_external_user_id].append(event)
            if (
                event.event_type in {CanonicalEventType.KILL, CanonicalEventType.DEATH}
                and event.target_external_user_id
            ):
                deaths_by_target[event.target_external_user_id] += 1

        feature_sets: list[FeatureSet] = []
        combat_actor_ids = {
            event.actor_external_user_id
            for event in bundle.events
            if event.event_type
            in {CanonicalEventType.KILL, CanonicalEventType.WEAPON_FIRE}
            and event.actor_external_user_id
        }
        participant_ids = (
            {participant.external_user_id for participant in bundle.participants}
            | combat_actor_ids
            | set(deaths_by_target)
        )

        for external_user_id in sorted(participant_ids):
            actor_events = events_by_actor.get(external_user_id, [])
            kills = [event for event in actor_events if event.event_type == CanonicalEventType.KILL]
            shots = [
                event
                for event in actor_events
                if event.event_type == CanonicalEventType.WEAPON_FIRE
            ]
            view_samples = [
                event
                for event in actor_events
                if event.event_type == CanonicalEventType.VIEW_SAMPLE
            ]
            position_samples = [
                event
                for event in actor_events
                if event.event_type == CanonicalEventType.POSITION_SAMPLE
            ]
            damages_dealt = [
                event
                for event in actor_events
                if event.event_type == CanonicalEventType.DAMAGE
            ]
            values = {
                "combat.kills_per_round": _safe_ratio(len(kills), total_rounds),
                "combat.deaths_per_round": _safe_ratio(
                    deaths_by_target[external_user_id], total_rounds
                ),
                "combat.headshot_rate": _safe_ratio(
                    sum(1 for event in kills if event.metadata.get("is_headshot") is True),
                    len(kills),
                ),
                "combat.shots_per_round": _safe_ratio(len(shots), total_rounds),
                "combat.estimated_hit_rate": min(
                    _safe_ratio(len(damages_dealt), len(shots)), 1.0
                ),
                **self._weapon_features(shots),
                **self._aim_features(view_samples, total_rounds),
                **self._movement_features(position_samples),
                "movement.stop_shoot_ratio": self._stop_shoot_ratio(shots, position_samples),
                "tempo.first_engagement_timing": self._first_engagement_timing(shots),
                "tempo.engagements_per_round": _safe_ratio(len(shots) + len(kills), total_rounds),
                "consistency.match_to_match_variance": 0.0,
            }
            feature_sets.append(
                FeatureSet(
                    tenant_id=bundle.tenant_id,
                    game_key=bundle.game_key,
                    platform_key=bundle.platform_key,
                    external_user_id=external_user_id,
                    match_external_id=bundle.match_external_id,
                    feature_version=CS2_FEATURE_SPEC_V1.feature_version,
                    scope=FeatureScope.PLAYER_MATCH,
                    values=values,
                    completeness_score=bundle.completeness_score,
                    sample_count=len(actor_events),
                )
            )
        return feature_sets

    def build_game_fingerprint(self, features: list[FeatureSet]) -> FingerprintVector:
        if not features:
            raise ValueError("at least one feature set is required")
        first = features[0]
        values = self._average_feature_values(features, CS2_FEATURE_SPEC_V1.ordered_names)
        values["consistency.match_to_match_variance"] = self._match_to_match_variance(features)
        vector = tuple(CS2_FEATURE_SPEC_V1.vectorize(values))
        return FingerprintVector(
            tenant_id=first.tenant_id,
            game_key=first.game_key,
            platform_key=first.platform_key,
            external_user_id=first.external_user_id,
            feature_version=CS2_FEATURE_SPEC_V1.feature_version,
            vector=vector,
            sample_count=sum(feature.sample_count for feature in features),
            completeness_score=sum(feature.completeness_score for feature in features)
            / len(features),
            metadata={"scope": "game_specific"},
        )

    def map_to_universal_traits(self, features: list[FeatureSet]) -> FingerprintVector:
        if not features:
            raise ValueError("at least one feature set is required")
        first = features[0]
        values = self._average_feature_values(features, CS2_FEATURE_SPEC_V1.ordered_names)
        values["consistency.match_to_match_variance"] = self._match_to_match_variance(features)
        universal_values = {
            "raw_mechanics": _clamp01(
                values["combat.headshot_rate"] * 0.35
                + values["combat.estimated_hit_rate"] * 0.25
                + min(values["combat.kills_per_round"], 1.5) / 1.5 * 0.4
            ),
            "aim_stability": _clamp01(1.0 / (1.0 + values["aim.yaw_delta_std"] / 20.0)),
            "reaction_tempo": _clamp01(
                1.0 / (1.0 + values["tempo.first_engagement_timing"] / 15000.0)
            ),
            "movement_control": _clamp01(
                min(values["movement.avg_velocity"], 300.0) / 300.0 * 0.6
                + values["movement.stop_shoot_ratio"] * 0.4
            ),
            "weapon_control": _clamp01(
                values["weapon.rifle_ratio"] * 0.5
                + values["weapon.sniper_ratio"] * 0.3
                + values["weapon.pistol_ratio"] * 0.2
            ),
            "aggression": _clamp01(min(values["tempo.engagements_per_round"], 40.0) / 40.0),
            "consistency": _clamp01(
                1.0 / (1.0 + values["consistency.match_to_match_variance"])
            ),
            "high_pressure_performance": _clamp01(
                min(values["combat.kills_per_round"], 1.5) / 1.5
            ),
        }
        return FingerprintVector(
            tenant_id=first.tenant_id,
            game_key="universal",
            platform_key=first.platform_key,
            external_user_id=first.external_user_id,
            feature_version=UNIVERSAL_TRAITS_V1.feature_version,
            vector=tuple(UNIVERSAL_TRAITS_V1.vectorize(universal_values)),
            sample_count=sum(feature.sample_count for feature in features),
            completeness_score=sum(feature.completeness_score for feature in features)
            / len(features),
            metadata={"source_game_key": first.game_key, "scope": "universal_traits"},
        )

    def _participants_from_frames(
        self,
        artifact: RawArtifact,
        kills: pd.DataFrame,
        shots: pd.DataFrame,
        ticks: pd.DataFrame,
    ) -> list[CanonicalParticipant]:
        players: dict[str, dict[str, Any]] = {}

        def add(external_user_id: Any, display_name: Any = None, team: Any = None) -> None:
            player_id = _clean_id(external_user_id) or _clean_id(display_name)
            if not player_id:
                return
            players.setdefault(player_id, {})
            if display_name is not None and pd.notna(display_name):
                players[player_id]["display_name"] = str(display_name)
            if team is not None and pd.notna(team):
                players[player_id]["team"] = str(team)

        for _, row in ticks.iterrows() if not ticks.empty else []:
            add(
                _value(row, ["steamid", "player_steamid"]),
                _value(row, ["name", "player_name"]),
                _value(row, ["team_name", "team", "side"]),
            )
        for _, row in kills.iterrows() if not kills.empty else []:
            add(_value(row, ["attacker_steamid"]), _value(row, ["attacker_name"]))
            add(_value(row, ["victim_steamid"]), _value(row, ["victim_name"]))
        for _, row in shots.iterrows() if not shots.empty else []:
            add(
                _value(row, ["player_steamid", "steamid", "shooter_steamid"]),
                _value(row, ["player_name", "name", "shooter_name"]),
                _value(row, ["team_name", "team", "side"]),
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
                    metadata={
                        "is_headshot": bool(_value(row, ["is_headshot", "headshot"]))
                    },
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
        for _, row in ticks.iterrows():
            tick = _int_value(_value(row, ["tick"]))
            player_id = _clean_id(
                _value(row, ["steamid", "player_steamid", "name", "player_name"])
            )
            if not player_id:
                continue
            x = _numeric(_value(row, ["X", "x"]))
            y = _numeric(_value(row, ["Y", "y"]))
            z = _numeric(_value(row, ["Z", "z"]))
            if x is not None and y is not None and z is not None:
                velocity = _numeric(_value(row, ["velocity", "speed"]))
                events.append(
                    CanonicalEvent(
                        tenant_id=artifact.tenant_id,
                        game_key=artifact.game_key,
                        platform_key=artifact.platform_key,
                        match_external_id=artifact.match_external_id,
                        event_type=CanonicalEventType.POSITION_SAMPLE,
                        round_or_phase=str(_value(row, ["round_num", "roundNum", "round"])),
                        timestamp_ms=_timestamp_ms_from_tick(tick, tickrate),
                        tick=tick,
                        actor_external_user_id=player_id,
                        x=x,
                        y=y,
                        z=z,
                        value=velocity,
                    )
                )
            if yaw_col and pitch_col:
                yaw = _numeric(row[yaw_col])
                pitch = _numeric(row[pitch_col])
                if yaw is not None and pitch is not None:
                    events.append(
                        CanonicalEvent(
                            tenant_id=artifact.tenant_id,
                            game_key=artifact.game_key,
                            platform_key=artifact.platform_key,
                            match_external_id=artifact.match_external_id,
                            event_type=CanonicalEventType.VIEW_SAMPLE,
                            round_or_phase=str(
                                _value(row, ["round_num", "roundNum", "round"])
                            ),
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

    def _weapon_features(self, shots: list[CanonicalEvent]) -> dict[str, float]:
        if not shots:
            return {
                "weapon.rifle_ratio": 0.0,
                "weapon.sniper_ratio": 0.0,
                "weapon.pistol_ratio": 0.0,
            }
        counts = defaultdict(int)
        for shot in shots:
            counts[_weapon_kind(shot.weapon)] += 1
        total = len(shots)
        return {
            "weapon.rifle_ratio": _safe_ratio(counts["rifle"], total),
            "weapon.sniper_ratio": _safe_ratio(counts["sniper"], total),
            "weapon.pistol_ratio": _safe_ratio(counts["pistol"], total),
        }

    def _aim_features(
        self, view_samples: list[CanonicalEvent], total_rounds: int
    ) -> dict[str, float]:
        del total_rounds
        if len(view_samples) < 2:
            return {
                "aim.yaw_delta_mean": 0.0,
                "aim.yaw_delta_std": 0.0,
                "aim.pitch_delta_mean": 0.0,
                "aim.pitch_delta_std": 0.0,
                "aim.flick_rate": 0.0,
            }
        ordered = sorted(view_samples, key=lambda event: event.tick or 0)
        yaw_deltas: list[float] = []
        pitch_deltas: list[float] = []
        for previous, current in zip(ordered, ordered[1:]):
            if previous.yaw is not None and current.yaw is not None:
                delta = abs(((current.yaw - previous.yaw + 180.0) % 360.0) - 180.0)
                yaw_deltas.append(delta)
            if previous.pitch is not None and current.pitch is not None:
                pitch_deltas.append(abs(current.pitch - previous.pitch))
        return {
            "aim.yaw_delta_mean": self._mean(yaw_deltas),
            "aim.yaw_delta_std": self._std(yaw_deltas),
            "aim.pitch_delta_mean": self._mean(pitch_deltas),
            "aim.pitch_delta_std": self._std(pitch_deltas),
            "aim.flick_rate": _safe_ratio(
                sum(1 for delta in yaw_deltas if delta >= 45.0), len(yaw_deltas)
            ),
        }

    def _movement_features(self, position_samples: list[CanonicalEvent]) -> dict[str, float]:
        velocities = [event.value for event in position_samples if event.value is not None]
        return {
            "movement.avg_velocity": self._mean(velocities),
            "movement.velocity_std": self._std(velocities),
        }

    def _stop_shoot_ratio(
        self, shots: list[CanonicalEvent], position_samples: list[CanonicalEvent]
    ) -> float:
        if not shots or not position_samples:
            return 0.0
        velocity_by_tick = {
            event.tick: event.value
            for event in position_samples
            if event.tick is not None and event.value is not None
        }
        stopped_shots = 0
        matched_shots = 0
        for shot in shots:
            if shot.tick not in velocity_by_tick:
                continue
            matched_shots += 1
            if (velocity_by_tick[shot.tick] or 0.0) <= 40.0:
                stopped_shots += 1
        return _safe_ratio(stopped_shots, matched_shots)

    def _first_engagement_timing(self, shots: list[CanonicalEvent]) -> float:
        first_by_round: dict[str, int] = {}
        for shot in shots:
            if shot.timestamp_ms is None:
                continue
            key = shot.round_or_phase or "unknown"
            first_by_round[key] = min(first_by_round.get(key, shot.timestamp_ms), shot.timestamp_ms)
        return self._mean(first_by_round.values())

    def _average_feature_values(
        self, features: list[FeatureSet], ordered_names: tuple[str, ...]
    ) -> dict[str, float]:
        values: dict[str, float] = {}
        for name in ordered_names:
            numbers = [
                float(feature.values.get(name, 0.0))
                for feature in features
                if feature.values.get(name) is not None
            ]
            values[name] = self._mean(numbers)
        return values

    def _match_to_match_variance(self, features: list[FeatureSet]) -> float:
        if len(features) < 2:
            return 0.0
        normalized_stds: list[float] = []
        for field_def in CS2_FEATURE_SPEC_V1.fields:
            if field_def.name == "consistency.match_to_match_variance":
                continue
            if field_def.lower_bound is None or field_def.upper_bound is None:
                continue
            scale = field_def.upper_bound - field_def.lower_bound
            if scale <= 0:
                continue
            per_match = [
                float(feature.values.get(field_def.name, 0.0)) for feature in features
            ]
            normalized_stds.append(min(self._std(per_match) / scale, 1.0))
        if not normalized_stds:
            return 0.0
        return self._mean(normalized_stds)

    def _mean(self, values: Any) -> float:
        numbers = [float(value) for value in values if value is not None]
        if not numbers:
            return 0.0
        return sum(numbers) / len(numbers)

    def _std(self, values: Any) -> float:
        numbers = [float(value) for value in values if value is not None]
        if len(numbers) < 2:
            return 0.0
        mean = self._mean(numbers)
        variance = sum((value - mean) ** 2 for value in numbers) / len(numbers)
        return math.sqrt(variance)
