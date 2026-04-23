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


def _to_pandas(value: Any) -> pd.DataFrame:
    if value is None:
        return pd.DataFrame()
    if isinstance(value, pd.DataFrame):
        return value.copy()
    if hasattr(value, "to_pandas"):
        return value.to_pandas()
    if isinstance(value, list):
        return pd.DataFrame(value)
    if isinstance(value, dict):
        return pd.DataFrame(value)
    return pd.DataFrame()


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
    ticks = _to_pandas(getattr(demo, "ticks", None)) if parse_ticks else pd.DataFrame()
    header = dict(getattr(demo, "header", {}) or {})
    return ParsedDemo(header=header, rounds=rounds, kills=kills, shots=shots, ticks=ticks)


def _parse_with_awpy_v1(demo_path: Path) -> ParsedDemo:
    from awpy import DemoParser  # type: ignore

    parser = DemoParser(demofile=str(demo_path), demo_id=demo_path.stem, parse_rate=128)
    payload = parser.parse()
    rounds_raw = payload.get("gameRounds", []) if isinstance(payload, dict) else []

    rounds = pd.json_normalize(rounds_raw) if rounds_raw else pd.DataFrame()

    kills_rows: list[dict[str, Any]] = []
    shots_rows: list[dict[str, Any]] = []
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

    header = {
        "map_name": payload.get("mapName") if isinstance(payload, dict) else None,
        "tick_rate": payload.get("tickRate") if isinstance(payload, dict) else None,
    }
    kills = pd.DataFrame(kills_rows)
    shots = pd.DataFrame(shots_rows)
    ticks = pd.DataFrame()
    return ParsedDemo(header=header, rounds=rounds, kills=kills, shots=shots, ticks=ticks)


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

