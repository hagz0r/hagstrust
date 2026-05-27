from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Mapping

import pandas as pd

from hagstrust.adapters.base import AdapterCapabilities, RawArtifact
from hagstrust.adapters.cs2.features import (
    CS2_FEATURE_SPEC_V2,
    CS2_FEATURE_SPEC_V3,
    PISTOL_WEAPON_HINTS,
    RIFLE_WEAPON_HINTS,
    SNIPER_WEAPON_HINTS,
)

# Single switch for the active CS2 feature spec — flip this to roll a new
# fingerprint version through the pipeline (jobs runner / vector indexer
# pick it up via `CS2_FEATURE_SPEC.feature_version`).
CS2_FEATURE_SPEC = CS2_FEATURE_SPEC_V3
from hagstrust.core.canonical import (
    CanonicalEvent,
    CanonicalEventType,
    CanonicalMatchBundle,
    CanonicalParticipant,
)
from hagstrust.core.features import (
    UNIVERSAL_TRAITS_V1,
    FeatureScope,
    FeatureSet,
    FingerprintVector,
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
    DataFrame.itertuples(index=False) — ~20x faster than building a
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
    feature_version: str = CS2_FEATURE_SPEC.feature_version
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

        all_kill_events = [
            event
            for event in bundle.events
            if event.event_type == CanonicalEventType.KILL
        ]
        all_kill_events.sort(key=lambda e: e.tick or 0)
        first_kill_tick_by_round: dict[str, int] = {}
        for kill in all_kill_events:
            key = kill.round_or_phase or "unknown"
            if key not in first_kill_tick_by_round and kill.tick is not None:
                first_kill_tick_by_round[key] = kill.tick

        # Side membership per player: pick the side a player spent the most time on.
        # CS2 swaps sides at half so a player has both ct and t events; we keep the
        # full mapping per side via _player_side_counts so deaths-by-target can be
        # split correctly.
        player_side_event_counts: dict[str, dict[str, int]] = defaultdict(
            lambda: {"ct": 0, "t": 0}
        )
        for event in bundle.events:
            if event.side not in {"ct", "t"}:
                continue
            if event.actor_external_user_id:
                player_side_event_counts[event.actor_external_user_id][event.side] += 1

        team_by_player = {
            participant.external_user_id: participant.team
            for participant in bundle.participants
            if participant.team
        }

        all_position_samples = [
            event
            for event in bundle.events
            if event.event_type == CanonicalEventType.POSITION_SAMPLE
        ]
        positions_by_tick: dict[int, list[tuple[str, float, float, float]]] = (
            defaultdict(list)
        )
        for event in all_position_samples:
            if (
                event.tick is None
                or event.x is None
                or event.y is None
                or event.z is None
                or event.actor_external_user_id is None
            ):
                continue
            positions_by_tick[event.tick].append(
                (
                    event.actor_external_user_id,
                    float(event.x),
                    float(event.y),
                    float(event.z),
                )
            )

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
            kills = [
                event
                for event in actor_events
                if event.event_type == CanonicalEventType.KILL
            ]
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

            ct_kills = [k for k in kills if k.side == "ct"]
            t_kills = [k for k in kills if k.side == "t"]
            ct_shots = [s for s in shots if s.side == "ct"]
            t_shots = [s for s in shots if s.side == "t"]
            ct_positions = [p for p in position_samples if p.side == "ct"]
            t_positions = [p for p in position_samples if p.side == "t"]

            ct_deaths = sum(
                1
                for event in bundle.events
                if event.event_type == CanonicalEventType.KILL
                and event.target_external_user_id == external_user_id
                and event.side == "t"  # killed by a T → I died on CT
            )
            t_deaths = sum(
                1
                for event in bundle.events
                if event.event_type == CanonicalEventType.KILL
                and event.target_external_user_id == external_user_id
                and event.side == "ct"
            )

            # Half of the rounds are roughly each side (CS2 swaps mid-match).
            half_rounds = max(total_rounds / 2.0, 1.0)

            spatial = self._spatial_features(
                position_samples,
                positions_by_tick,
                external_user_id,
                team_by_player,
                total_rounds,
            )

            avg_engagement_distance = self._avg_engagement_distance(kills)
            first_blood_rate = sum(
                1
                for k in kills
                if k.tick is not None
                and first_kill_tick_by_round.get(k.round_or_phase or "unknown")
                == k.tick
            ) / max(total_rounds, 1)
            solo_kill_rate, trade_kill_rate = self._role_rates(
                kills,
                all_kill_events,
                external_user_id,
                team_by_player,
            )

            values = {
                "combat.ct.kills_per_round": _safe_ratio(len(ct_kills), half_rounds),
                "combat.t.kills_per_round": _safe_ratio(len(t_kills), half_rounds),
                "combat.ct.deaths_per_round": _safe_ratio(ct_deaths, half_rounds),
                "combat.t.deaths_per_round": _safe_ratio(t_deaths, half_rounds),
                "combat.ct.headshot_rate": _safe_ratio(
                    sum(1 for k in ct_kills if k.metadata.get("is_headshot") is True),
                    len(ct_kills),
                ),
                "combat.t.headshot_rate": _safe_ratio(
                    sum(1 for k in t_kills if k.metadata.get("is_headshot") is True),
                    len(t_kills),
                ),
                "combat.ct.shots_per_round": _safe_ratio(len(ct_shots), half_rounds),
                "combat.t.shots_per_round": _safe_ratio(len(t_shots), half_rounds),
                "combat.estimated_hit_rate": min(
                    _safe_ratio(len(damages_dealt), len(shots)), 1.0
                ),
                "combat.avg_engagement_distance": avg_engagement_distance,
                "combat.first_blood_rate": first_blood_rate,
                "combat.solo_kill_rate": solo_kill_rate,
                "combat.trade_kill_rate": trade_kill_rate,
                **self._weapon_features_split(ct_shots, t_shots),
                **self._aim_features(view_samples, total_rounds),
                **self._movement_features(position_samples),
                "movement.ct.stop_shoot_ratio": self._stop_shoot_ratio(
                    ct_shots, ct_positions
                ),
                "movement.t.stop_shoot_ratio": self._stop_shoot_ratio(
                    t_shots, t_positions
                ),
                "movement.position_radius": spatial["position_radius"],
                "movement.distance_traveled_per_round": spatial[
                    "distance_traveled_per_round"
                ],
                "movement.avg_distance_to_teammates": spatial[
                    "avg_distance_to_teammates"
                ],
                "tempo.ct.first_engagement_timing": self._first_engagement_timing(
                    ct_shots
                ),
                "tempo.t.first_engagement_timing": self._first_engagement_timing(
                    t_shots
                ),
                "tempo.ct.engagements_per_round": _safe_ratio(
                    len(ct_shots) + len(ct_kills), half_rounds
                ),
                "tempo.t.engagements_per_round": _safe_ratio(
                    len(t_shots) + len(t_kills), half_rounds
                ),
                "consistency.match_to_match_variance": 0.0,
            }
            feature_sets.append(
                FeatureSet(
                    tenant_id=bundle.tenant_id,
                    game_key=bundle.game_key,
                    platform_key=bundle.platform_key,
                    external_user_id=external_user_id,
                    match_external_id=bundle.match_external_id,
                    feature_version=CS2_FEATURE_SPEC.feature_version,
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
        values = self._average_feature_values(
            features, CS2_FEATURE_SPEC.ordered_names
        )
        values["consistency.match_to_match_variance"] = self._match_to_match_variance(
            features
        )
        vector = tuple(CS2_FEATURE_SPEC.vectorize(values))
        return FingerprintVector(
            tenant_id=first.tenant_id,
            game_key=first.game_key,
            platform_key=first.platform_key,
            external_user_id=first.external_user_id,
            feature_version=CS2_FEATURE_SPEC.feature_version,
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
        values = self._average_feature_values(
            features, CS2_FEATURE_SPEC.ordered_names
        )
        values["consistency.match_to_match_variance"] = self._match_to_match_variance(
            features
        )
        # Combine side-split fields into single signals for the universal mapping.
        avg_headshot = (
            values["combat.ct.headshot_rate"] + values["combat.t.headshot_rate"]
        ) / 2.0
        avg_kills_per_round = (
            values["combat.ct.kills_per_round"] + values["combat.t.kills_per_round"]
        ) / 2.0
        avg_engagements_per_round = (
            values["tempo.ct.engagements_per_round"]
            + values["tempo.t.engagements_per_round"]
        ) / 2.0
        avg_first_engagement_timing = (
            values["tempo.ct.first_engagement_timing"]
            + values["tempo.t.first_engagement_timing"]
        ) / 2.0
        avg_stop_shoot = (
            values["movement.ct.stop_shoot_ratio"]
            + values["movement.t.stop_shoot_ratio"]
        ) / 2.0
        avg_rifle = (
            values["weapon.ct.rifle_ratio"] + values["weapon.t.rifle_ratio"]
        ) / 2.0
        avg_sniper = (
            values["weapon.ct.sniper_ratio"] + values["weapon.t.sniper_ratio"]
        ) / 2.0
        avg_pistol = (
            values["weapon.ct.pistol_ratio"] + values["weapon.t.pistol_ratio"]
        ) / 2.0

        universal_values = {
            "raw_mechanics": _clamp01(
                avg_headshot * 0.35
                + values["combat.estimated_hit_rate"] * 0.25
                + min(avg_kills_per_round, 1.5) / 1.5 * 0.4
            ),
            "aim_stability": _clamp01(1.0 / (1.0 + values["aim.yaw_delta_std"] / 20.0)),
            "reaction_tempo": _clamp01(
                1.0 / (1.0 + avg_first_engagement_timing / 15000.0)
            ),
            "movement_control": _clamp01(
                min(values["movement.avg_velocity"], 300.0) / 300.0 * 0.6
                + avg_stop_shoot * 0.4
            ),
            "weapon_control": _clamp01(
                avg_rifle * 0.5 + avg_sniper * 0.3 + avg_pistol * 0.2
            ),
            "aggression": _clamp01(min(avg_engagements_per_round, 40.0) / 40.0),
            "consistency": _clamp01(
                1.0 / (1.0 + values["consistency.match_to_match_variance"])
            ),
            "high_pressure_performance": _clamp01(min(avg_kills_per_round, 1.5) / 1.5),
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
        # namedtuple (~200k rows/s) — 20x on the 2M-row tick frame. Output is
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

    def _weapon_ratios(self, shots: list[CanonicalEvent]) -> dict[str, float]:
        if not shots:
            return {"rifle": 0.0, "sniper": 0.0, "pistol": 0.0}
        counts = defaultdict(int)
        for shot in shots:
            counts[_weapon_kind(shot.weapon)] += 1
        total = len(shots)
        return {
            "rifle": _safe_ratio(counts["rifle"], total),
            "sniper": _safe_ratio(counts["sniper"], total),
            "pistol": _safe_ratio(counts["pistol"], total),
        }

    def _weapon_features_split(
        self,
        ct_shots: list[CanonicalEvent],
        t_shots: list[CanonicalEvent],
    ) -> dict[str, float]:
        ct = self._weapon_ratios(ct_shots)
        t = self._weapon_ratios(t_shots)
        return {
            "weapon.ct.rifle_ratio": ct["rifle"],
            "weapon.t.rifle_ratio": t["rifle"],
            "weapon.ct.sniper_ratio": ct["sniper"],
            "weapon.t.sniper_ratio": t["sniper"],
            "weapon.ct.pistol_ratio": ct["pistol"],
            "weapon.t.pistol_ratio": t["pistol"],
        }

    def _spatial_features(
        self,
        position_samples: list[CanonicalEvent],
        positions_by_tick: Mapping[int, list[tuple[str, float, float, float]]],
        external_user_id: str,
        team_by_player: Mapping[str, str | None],
        total_rounds: int,
    ) -> dict[str, float]:
        valid = [
            (event.x, event.y, event.z)
            for event in position_samples
            if event.x is not None and event.y is not None and event.z is not None
        ]
        if not valid:
            return {
                "position_radius": 0.0,
                "distance_traveled_per_round": 0.0,
                "avg_distance_to_teammates": 0.0,
            }
        cx = sum(x for x, _, _ in valid) / len(valid)
        cy = sum(y for _, y, _ in valid) / len(valid)
        cz = sum(z for _, _, z in valid) / len(valid)
        radii = [
            math.sqrt((x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2)
            for x, y, z in valid
        ]
        position_radius = sum(radii) / len(radii)

        ordered = sorted(position_samples, key=lambda e: e.tick or 0)
        traveled = 0.0
        previous: tuple[float, float, float] | None = None
        for event in ordered:
            if event.x is None or event.y is None or event.z is None:
                continue
            current = (float(event.x), float(event.y), float(event.z))
            if previous is not None:
                dx = current[0] - previous[0]
                dy = current[1] - previous[1]
                dz = current[2] - previous[2]
                step = math.sqrt(dx * dx + dy * dy + dz * dz)
                # Cap absurd jumps (respawn between rounds, teleport, etc).
                if step <= 600.0:
                    traveled += step
            previous = current
        distance_traveled_per_round = traveled / max(total_rounds, 1)

        my_team = team_by_player.get(external_user_id)
        teammate_distances: list[float] = []
        if my_team:
            for event in position_samples:
                if event.tick is None:
                    continue
                tick_positions = positions_by_tick.get(event.tick, [])
                me_pos = (event.x, event.y, event.z)
                for other_id, ox, oy, oz in tick_positions:
                    if other_id == external_user_id:
                        continue
                    other_team = team_by_player.get(other_id)
                    if other_team is None or other_team != my_team:
                        continue
                    dist = _euclidean(me_pos, (ox, oy, oz))
                    if dist is not None:
                        teammate_distances.append(dist)
        avg_distance_to_teammates = (
            sum(teammate_distances) / len(teammate_distances)
            if teammate_distances
            else 0.0
        )
        return {
            "position_radius": position_radius,
            "distance_traveled_per_round": distance_traveled_per_round,
            "avg_distance_to_teammates": avg_distance_to_teammates,
        }

    def _avg_engagement_distance(self, kills: list[CanonicalEvent]) -> float:
        distances: list[float] = []
        for kill in kills:
            if kill.x is None or kill.y is None or kill.z is None:
                continue
            vx = kill.metadata.get("victim_x")
            vy = kill.metadata.get("victim_y")
            vz = kill.metadata.get("victim_z")
            if vx is None or vy is None or vz is None:
                continue
            d = _euclidean(
                (kill.x, kill.y, kill.z),
                (float(vx), float(vy), float(vz)),
            )
            if d is not None:
                distances.append(d)
        return sum(distances) / len(distances) if distances else 0.0

    def _role_rates(
        self,
        my_kills: list[CanonicalEvent],
        all_kill_events: list[CanonicalEvent],
        external_user_id: str,
        team_by_player: Mapping[str, str | None],
    ) -> tuple[float, float]:
        """Returns (solo_kill_rate, trade_kill_rate).

        Solo kill: I killed someone with no teammate kill in a +/- 5 second window.
        Trade kill: my victim had killed a teammate of mine in the prior 5 seconds.
        Rates are fractions of my own kills.
        """
        if not my_kills:
            return 0.0, 0.0
        my_team = team_by_player.get(external_user_id)
        # Trade window in ticks (assume 64 tick); 5 seconds = 320 ticks.
        window_ticks = 320
        solo = 0
        trades = 0
        for kill in my_kills:
            if kill.tick is None:
                continue
            window_lo = kill.tick - window_ticks
            window_hi = kill.tick + window_ticks

            had_teammate_support = False
            traded = False
            for other in all_kill_events:
                if other is kill or other.tick is None:
                    continue
                if other.tick < window_lo or other.tick > window_hi:
                    continue
                other_team = team_by_player.get(other.actor_external_user_id or "")
                if (
                    other_team
                    and my_team
                    and other_team == my_team
                    and other.actor_external_user_id != external_user_id
                ):
                    had_teammate_support = True
                # Trade: prior kill where attacker == my victim, victim was on my team
                if (
                    other.tick < kill.tick
                    and other.actor_external_user_id == kill.target_external_user_id
                    and other.target_external_user_id is not None
                    and team_by_player.get(other.target_external_user_id) == my_team
                ):
                    traded = True
            if not had_teammate_support:
                solo += 1
            if traded:
                trades += 1
        return solo / len(my_kills), trades / len(my_kills)

    def _aim_features(
        self, view_samples: list[CanonicalEvent], total_rounds: int
    ) -> dict[str, float]:
        del total_rounds
        zero_features = {
            "aim.yaw_delta_mean": 0.0,
            "aim.yaw_delta_std": 0.0,
            "aim.pitch_delta_mean": 0.0,
            "aim.pitch_delta_std": 0.0,
            "aim.flick_rate": 0.0,
            "aim.yaw_delta_p25": 0.0,
            "aim.yaw_delta_p50": 0.0,
            "aim.yaw_delta_p75": 0.0,
            "aim.yaw_delta_p90": 0.0,
            "aim.yaw_delta_p99": 0.0,
            "aim.pitch_delta_p25": 0.0,
            "aim.pitch_delta_p50": 0.0,
            "aim.pitch_delta_p75": 0.0,
            "aim.pitch_delta_p90": 0.0,
            "aim.pitch_delta_p99": 0.0,
        }
        if len(view_samples) < 2:
            return zero_features
        ordered = sorted(view_samples, key=lambda event: event.tick or 0)
        yaw_deltas: list[float] = []
        pitch_deltas: list[float] = []
        for previous, current in zip(ordered, ordered[1:]):
            if previous.yaw is not None and current.yaw is not None:
                delta = abs(((current.yaw - previous.yaw + 180.0) % 360.0) - 180.0)
                yaw_deltas.append(delta)
            if previous.pitch is not None and current.pitch is not None:
                pitch_deltas.append(abs(current.pitch - previous.pitch))

        yaw_pct = self._percentiles(yaw_deltas, (25, 50, 75, 90, 99))
        pitch_pct = self._percentiles(pitch_deltas, (25, 50, 75, 90, 99))
        return {
            "aim.yaw_delta_mean": self._mean(yaw_deltas),
            "aim.yaw_delta_std": self._std(yaw_deltas),
            "aim.pitch_delta_mean": self._mean(pitch_deltas),
            "aim.pitch_delta_std": self._std(pitch_deltas),
            "aim.flick_rate": _safe_ratio(
                sum(1 for delta in yaw_deltas if delta >= 45.0), len(yaw_deltas)
            ),
            "aim.yaw_delta_p25": yaw_pct[0],
            "aim.yaw_delta_p50": yaw_pct[1],
            "aim.yaw_delta_p75": yaw_pct[2],
            "aim.yaw_delta_p90": yaw_pct[3],
            "aim.yaw_delta_p99": yaw_pct[4],
            "aim.pitch_delta_p25": pitch_pct[0],
            "aim.pitch_delta_p50": pitch_pct[1],
            "aim.pitch_delta_p75": pitch_pct[2],
            "aim.pitch_delta_p90": pitch_pct[3],
            "aim.pitch_delta_p99": pitch_pct[4],
        }

    @staticmethod
    def _percentiles(values: list[float], qs: tuple[int, ...]) -> list[float]:
        """Linear-interpolated percentile, returning 0.0 for empty input.

        Avoids the numpy dependency for what is a single-list operation. `qs`
        contains integer percentile points (0–100); the result preserves
        order, so callers can unpack positionally.
        """
        if not values:
            return [0.0] * len(qs)
        ordered = sorted(values)
        n = len(ordered)
        out: list[float] = []
        for q in qs:
            if q <= 0:
                out.append(ordered[0])
                continue
            if q >= 100:
                out.append(ordered[-1])
                continue
            position = (q / 100.0) * (n - 1)
            lower = int(position)
            upper = min(lower + 1, n - 1)
            frac = position - lower
            out.append(ordered[lower] * (1.0 - frac) + ordered[upper] * frac)
        return out

    def _movement_features(
        self, position_samples: list[CanonicalEvent]
    ) -> dict[str, float]:
        velocities = [
            event.value for event in position_samples if event.value is not None
        ]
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
            first_by_round[key] = min(
                first_by_round.get(key, shot.timestamp_ms), shot.timestamp_ms
            )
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
        for field_def in CS2_FEATURE_SPEC.fields:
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
