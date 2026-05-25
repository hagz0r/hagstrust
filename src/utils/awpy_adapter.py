from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(slots=True)
class ParsedDemo:
    header: dict[str, Any]
    rounds: pd.DataFrame
    kills: pd.DataFrame
    shots: pd.DataFrame
    ticks: pd.DataFrame
    damages: pd.DataFrame


_STEAMID_COLUMN_HINTS = ("steamid",)


def _preserve_steamid_precision(frame: pd.DataFrame) -> pd.DataFrame:
    """Pin SteamID-like columns to nullable Int64 before pandas float-coerces.

    SteamID64 values (~7.6e16) exceed float64's exact-integer range (2^53),
    so the moment pandas downcasts an int column to float (which it does
    automatically when the column contains NaN), the last 1-2 digits round
    to whatever float64 can represent — silently corrupting every value.
    The damage is irreversible after the fact.

    We prevent it: any column whose name contains "steamid" gets cast to
    pandas' nullable `Int64` immediately. Nullable Int64 preserves NaN as
    `pd.NA` and the integer values exactly, so downstream code (kills →
    accounts join, fingerprint indexing, etc.) sees real Steam IDs.

    If the column is already float64 (e.g. the awpy frame arrived
    pre-corrupted), we leave it as-is — `_build_name_to_steamid` /
    `_repair_steamid_columns` still has a chance to recover via name
    lookup. We don't want to "lock in" a corrupted value as Int64.
    """
    if frame.empty:
        return frame
    for col in frame.columns:
        if any(hint in col.lower() for hint in _STEAMID_COLUMN_HINTS):
            series = frame[col]
            if pd.api.types.is_integer_dtype(series):
                frame[col] = series.astype("Int64")
    return frame


def _to_pandas(value: Any) -> pd.DataFrame:
    if value is None:
        return pd.DataFrame()
    if isinstance(value, pd.DataFrame):
        df = value.copy()
    elif hasattr(value, "to_pandas"):
        # polars: use_pyarrow_extension_array=True keeps Int64 → Int64 (nullable)
        # instead of degrading to float64-with-NaN. pandas DataFrame already
        # ignores the kwarg if present; older polars rejects it via TypeError.
        try:
            df = value.to_pandas(use_pyarrow_extension_array=True)
        except TypeError:
            df = value.to_pandas()
    elif isinstance(value, list):
        df = pd.DataFrame(value)
    elif isinstance(value, dict):
        df = pd.DataFrame(value)
    else:
        df = pd.DataFrame()
    return _preserve_steamid_precision(df)


def _build_name_to_steamid(*frames: tuple[pd.DataFrame, list[tuple[str, str]]]) -> dict[str, int]:
    """Collect authoritative name→steamid pairs from frames where steamid is int.

    awpy v2 returns damages.attacker_steamid as float64 which loses precision
    on 17-digit steamid64 values. ticks/kills/shots return int64 — use those.
    """
    mapping: dict[str, int] = {}
    for frame, columns in frames:
        if frame.empty:
            continue
        for name_col, steamid_col in columns:
            if name_col not in frame.columns or steamid_col not in frame.columns:
                continue
            if not pd.api.types.is_integer_dtype(frame[steamid_col]):
                continue
            for name, steamid in zip(frame[name_col], frame[steamid_col]):
                if pd.isna(name) or pd.isna(steamid):
                    continue
                mapping[str(name)] = int(steamid)
    return mapping


def _repair_steamid_columns(
    frame: pd.DataFrame,
    name_to_steamid: dict[str, int],
    column_pairs: list[tuple[str, str]],
) -> pd.DataFrame:
    """Replace lossy float64 steamid columns with str-form steamids looked up by name.

    pandas upcasts mixed int/float columns back to float64 (losing precision again),
    but object-dtype string columns stay safe. We always overwrite the steamid column
    when a corresponding name column exists — even if it was already int — so the
    output dtype is consistent.
    """
    if frame.empty or not name_to_steamid:
        return frame
    repaired = frame.copy()
    name_to_str = {name: str(steamid) for name, steamid in name_to_steamid.items()}
    for name_col, steamid_col in column_pairs:
        if name_col not in repaired.columns:
            continue
        repaired[steamid_col] = repaired[name_col].map(name_to_str)
    return repaired


def _parse_with_awpy_v2(
    demo_path: Path,
    parse_ticks: bool,
    tick_player_props: list[str] | None,
    events: list[str] | None,
    verbose: bool = False,
) -> ParsedDemo:
    from awpy import Demo  # type: ignore

    demo = Demo(path=demo_path, verbose=verbose)
    parse_kwargs: dict[str, Any] = {}
    if events is not None:
        parse_kwargs["events"] = events
    if tick_player_props is not None:
        parse_kwargs["player_props"] = tick_player_props
    demo.parse(**parse_kwargs)

    rounds = _to_pandas(getattr(demo, "rounds", None))
    kills = _to_pandas(getattr(demo, "kills", None))
    shots = _to_pandas(getattr(demo, "shots", None))
    damages = _to_pandas(getattr(demo, "damages", None))
    ticks = _to_pandas(getattr(demo, "ticks", None)) if parse_ticks else pd.DataFrame()
    header = dict(getattr(demo, "header", {}) or {})

    name_to_steamid = _build_name_to_steamid(
        (kills, [("attacker_name", "attacker_steamid"), ("victim_name", "victim_steamid")]),
        (shots, [("player_name", "player_steamid")]),
        (ticks, [("name", "steamid")]),
    )
    kills = _repair_steamid_columns(
        kills,
        name_to_steamid,
        [("attacker_name", "attacker_steamid"), ("victim_name", "victim_steamid")],
    )
    shots = _repair_steamid_columns(
        shots,
        name_to_steamid,
        [("player_name", "player_steamid")],
    )
    ticks = _repair_steamid_columns(
        ticks,
        name_to_steamid,
        [("name", "steamid")],
    )
    damages = _repair_steamid_columns(
        damages,
        name_to_steamid,
        [("attacker_name", "attacker_steamid"), ("victim_name", "victim_steamid")],
    )

    return ParsedDemo(
        header=header,
        rounds=rounds,
        kills=kills,
        shots=shots,
        ticks=ticks,
        damages=damages,
    )


def _parse_with_awpy_v1(demo_path: Path) -> ParsedDemo:
    from awpy import DemoParser  # type: ignore

    parser = DemoParser(demofile=str(demo_path), demo_id=demo_path.stem, parse_rate=128)
    payload = parser.parse()
    rounds_raw = payload.get("gameRounds", []) if isinstance(payload, dict) else []

    rounds = pd.json_normalize(rounds_raw) if rounds_raw else pd.DataFrame()

    kills_rows: list[dict[str, Any]] = []
    shots_rows: list[dict[str, Any]] = []
    damages_rows: list[dict[str, Any]] = []
    for round_obj in rounds_raw:
        round_num = round_obj.get("roundNum")
        for kill in round_obj.get("kills", []):
            row = dict(kill)
            row["round_num"] = round_num
            kills_rows.append(row)
        for shot in round_obj.get("weaponFires", []):
            row = dict(shot)
            row["round_num"] = round_num
            shots_rows.append(row)
        for damage in round_obj.get("damages", []):
            row = dict(damage)
            row["round_num"] = round_num
            damages_rows.append(row)

    header = {
        "map_name": payload.get("mapName") if isinstance(payload, dict) else None,
        "tick_rate": payload.get("tickRate") if isinstance(payload, dict) else None,
    }
    kills = pd.DataFrame(kills_rows)
    shots = pd.DataFrame(shots_rows)
    damages = pd.DataFrame(damages_rows)
    ticks = pd.DataFrame()
    return ParsedDemo(
        header=header,
        rounds=rounds,
        kills=kills,
        shots=shots,
        ticks=ticks,
        damages=damages,
    )


def parse_demo_with_awpy(
    demo_path: Path,
    parse_ticks: bool = True,
    tick_player_props: list[str] | None = None,
    events: list[str] | None = None,
    verbose: bool = False,
) -> ParsedDemo:
    try:
        return _parse_with_awpy_v2(
            demo_path=demo_path,
            parse_ticks=parse_ticks,
            tick_player_props=tick_player_props,
            events=events,
            verbose=verbose,
        )
    except Exception as modern_error:
        try:
            return _parse_with_awpy_v1(demo_path=demo_path)
        except Exception as legacy_error:
            raise RuntimeError(
                "awpy parsing failed with both v2 and v1 style APIs. "
                f"v2_error={modern_error!r}; v1_error={legacy_error!r}"
            ) from legacy_error

