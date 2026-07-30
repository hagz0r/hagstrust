from __future__ import annotations

import argparse
import bisect
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from tqdm import tqdm

from config import load_config
from utils.data_io import write_parquet
from utils.logging_utils import configure_logging

LOGGER = logging.getLogger("extract_micro_events")

MICRO_EVENTS = [
    "round_freeze_end",
    "round_officially_ended",
    "weapon_fire",
    "player_hurt",
]

PLAYER_PROP_BATCHES = [
    [
        "yaw",
        "pitch",
        "eye_yaw",
        "eye_pitch",
        "view_yaw",
        "view_pitch",
        "X",
        "Y",
        "Z",
        "velocity",
        "velocity_X",
        "velocity_Y",
        "velocity_Z",
        "velocity_x",
        "velocity_y",
        "velocity_z",
        "m_vecVelocity[0]",
        "m_vecVelocity[1]",
        "m_vecVelocity[2]",
        "m_vecAbsVelocity[0]",
        "m_vecAbsVelocity[1]",
        "m_vecAbsVelocity[2]",
    ],
    ["yaw", "pitch", "X", "Y", "Z", "velocity_X", "velocity_Y", "velocity_Z"],
    ["yaw", "pitch", "X", "Y", "Z"],
    ["X", "Y", "Z"],
]

AIM_COLUMNS = [
    "demo_file",
    "player_id",
    "player_name",
    "tick",
    "timestamp",
    "round_num",
    "yaw",
    "pitch",
    "yaw_unwrapped",
]

SHOTS_COLUMNS = [
    "demo_file",
    "player_id",
    "player_name",
    "tick",
    "timestamp",
    "round_num",
    "weapon",
    "shot_index",
    "ammo_before",
    "ammo_after",
    "is_hit",
    "is_hit_source",
]

MOVEMENT_COLUMNS = [
    "demo_file",
    "player_id",
    "player_name",
    "tick",
    "timestamp",
    "round_num",
    "x",
    "y",
    "z",
    "velocity",
]

DAMAGE_COLUMNS = [
    "demo_file",
    "attacker_id",
    "attacker_name",
    "victim_id",
    "victim_name",
    "tick",
    "timestamp",
    "round_num",
    "weapon",
    "hitgroup",
    "dmg_health",
    "dmg_health_real",
    "dmg_armor",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract micro-level behavioral data from parsed CS2 demos."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.json"),
        help="Path to JSON config file.",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=None,
        help="Directory with extracted .dem files. Defaults to config directories.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory for micro parquet files.",
    )
    parser.add_argument(
        "--tick-step",
        type=int,
        default=8,
        help="Store every Nth tick for aim/movement to avoid huge parquet files.",
    )
    parser.add_argument(
        "--hit-window-ticks",
        type=int,
        default=16,
        help="Window after weapon_fire used to infer shot hits from damage events.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional limit for number of demo files.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Logging level (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser.parse_args()


def _to_pandas(value: Any) -> pd.DataFrame:
    if value is None:
        return pd.DataFrame()
    if isinstance(value, pd.DataFrame):
        return value.copy()
    if hasattr(value, "to_pandas"):
        return value.to_pandas()
    return pd.DataFrame(value)


def _first_existing_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    for column in candidates:
        if column in df.columns:
            return column
    return None


def _series_or_na(df: pd.DataFrame, candidates: list[str]) -> pd.Series:
    column = _first_existing_column(df, candidates)
    if column is not None:
        return df[column]
    return pd.Series([pd.NA] * len(df), index=df.index)


def _numeric_series(df: pd.DataFrame, candidates: list[str]) -> pd.Series:
    return pd.to_numeric(_series_or_na(df, candidates), errors="coerce")


def _normalize_id_value(value: Any) -> Any:
    if pd.isna(value):
        return pd.NA
    try:
        return str(int(value))
    except Exception:
        text = str(value).strip()
        return text if text else pd.NA


def _player_id_series(df: pd.DataFrame, id_candidates: list[str], name_candidates: list[str]) -> pd.Series:
    ids = _series_or_na(df, id_candidates).map(_normalize_id_value)
    names = _series_or_na(df, name_candidates).map(_normalize_id_value)
    return ids.fillna(names)


def normalize_yaw_degrees(series: pd.Series) -> pd.Series:
    yaw = pd.to_numeric(series, errors="coerce")
    return ((yaw + 180.0) % 360.0) - 180.0


def unwrap_yaw_degrees(series: pd.Series) -> pd.Series:
    raw = normalize_yaw_degrees(series)
    output = pd.Series([pd.NA] * len(raw), index=raw.index, dtype="Float64")
    valid = raw.dropna()
    if valid.empty:
        return output

    values = valid.reset_index(drop=True)
    deltas = ((values.diff() + 180.0) % 360.0) - 180.0
    deltas.iloc[0] = 0.0
    unwrapped = values.iloc[0] + deltas.cumsum()
    output.loc[valid.index] = unwrapped.to_numpy()
    return output


def _timestamp_from_tick(df: pd.DataFrame, tickrate: int) -> pd.Series:
    if "timestamp" in df.columns:
        return pd.to_numeric(df["timestamp"], errors="coerce")
    if "game_time" in df.columns:
        return pd.to_numeric(df["game_time"], errors="coerce")
    return pd.to_numeric(df["tick"], errors="coerce") / float(tickrate)


def _downsample_ticks(df: pd.DataFrame, tick_step: int) -> pd.DataFrame:
    if df.empty or tick_step <= 1 or "tick" not in df.columns:
        return df.copy()
    ticks = pd.to_numeric(df["tick"], errors="coerce")
    return df.loc[(ticks % tick_step) == 0].copy()


def _parse_demo(demo_path: Path):
    from awpy import Demo  # type: ignore

    errors: list[str] = []
    for player_props in PLAYER_PROP_BATCHES:
        try:
            demo = Demo(path=demo_path, verbose=False)
            demo.parse(events=MICRO_EVENTS, player_props=player_props)
            return demo
        except Exception as err:
            errors.append(f"{player_props}: {err!r}")
    raise RuntimeError("Could not parse demo for micro events. Attempts: " + " | ".join(errors))


def _extract_aim(ticks: pd.DataFrame, demo_file: str, tickrate: int, tick_step: int) -> pd.DataFrame:
    ticks = _downsample_ticks(ticks, tick_step).reset_index(drop=True)
    yaw_col = _first_existing_column(
        ticks,
        ["yaw", "eye_yaw", "view_yaw", "m_angEyeAngles[1]", "m_angRotation[1]"],
    )
    pitch_col = _first_existing_column(
        ticks,
        ["pitch", "eye_pitch", "view_pitch", "m_angEyeAngles[0]", "m_angRotation[0]"],
    )
    if ticks.empty or yaw_col is None or pitch_col is None:
        return pd.DataFrame(columns=AIM_COLUMNS)

    aim = pd.DataFrame(
        {
            "demo_file": demo_file,
            "player_id": _player_id_series(ticks, ["steamid", "player_steamid"], ["name", "player_name"]),
            "player_name": _series_or_na(ticks, ["name", "player_name"]),
            "tick": pd.to_numeric(ticks["tick"], errors="coerce"),
            "timestamp": _timestamp_from_tick(ticks, tickrate),
            "round_num": _series_or_na(ticks, ["round_num", "roundNum", "round"]),
            "yaw": normalize_yaw_degrees(ticks[yaw_col]),
            "pitch": pd.to_numeric(ticks[pitch_col], errors="coerce"),
        }
    )
    aim = aim.dropna(subset=["player_id", "tick", "yaw", "pitch"])
    aim = aim.sort_values(["demo_file", "player_id", "tick"]).reset_index(drop=True)
    aim["yaw_unwrapped"] = pd.NA
    for _, index in aim.groupby(["demo_file", "player_id"], dropna=False).groups.items():
        aim.loc[index, "yaw_unwrapped"] = unwrap_yaw_degrees(aim.loc[index, "yaw"])
    return aim[AIM_COLUMNS]


def _velocity_series(ticks: pd.DataFrame) -> pd.Series:
    velocity_col = _first_existing_column(ticks, ["velocity", "speed"])
    if velocity_col is not None:
        return pd.to_numeric(ticks[velocity_col], errors="coerce")

    vx = _numeric_series(ticks, ["velocity_X", "velocity_x", "vel_x", "m_vecVelocity[0]", "m_vecAbsVelocity[0]"])
    vy = _numeric_series(ticks, ["velocity_Y", "velocity_y", "vel_y", "m_vecVelocity[1]", "m_vecAbsVelocity[1]"])
    vz = _numeric_series(ticks, ["velocity_Z", "velocity_z", "vel_z", "m_vecVelocity[2]", "m_vecAbsVelocity[2]"])
    if vx.notna().any() or vy.notna().any() or vz.notna().any():
        return (vx.fillna(0.0) ** 2 + vy.fillna(0.0) ** 2 + vz.fillna(0.0) ** 2) ** 0.5
    return pd.Series([pd.NA] * len(ticks), index=ticks.index)


def _extract_movement(ticks: pd.DataFrame, demo_file: str, tickrate: int, tick_step: int) -> pd.DataFrame:
    ticks = _downsample_ticks(ticks, tick_step).reset_index(drop=True)
    if ticks.empty:
        return pd.DataFrame(columns=MOVEMENT_COLUMNS)

    movement = pd.DataFrame(
        {
            "demo_file": demo_file,
            "player_id": _player_id_series(ticks, ["steamid", "player_steamid"], ["name", "player_name"]),
            "player_name": _series_or_na(ticks, ["name", "player_name"]),
            "tick": pd.to_numeric(ticks["tick"], errors="coerce"),
            "timestamp": _timestamp_from_tick(ticks, tickrate),
            "round_num": _series_or_na(ticks, ["round_num", "roundNum", "round"]),
            "x": _numeric_series(ticks, ["X", "x"]),
            "y": _numeric_series(ticks, ["Y", "y"]),
            "z": _numeric_series(ticks, ["Z", "z"]),
            "velocity": _velocity_series(ticks),
        }
    )
    movement = movement.dropna(subset=["player_id", "tick", "x", "y", "z"])
    movement = movement.sort_values(["demo_file", "player_id", "tick"]).reset_index(drop=True)
    return movement[MOVEMENT_COLUMNS]


def _standardize_damages(damages: pd.DataFrame, demo_file: str, tickrate: int) -> pd.DataFrame:
    if damages.empty or "tick" not in damages.columns:
        return pd.DataFrame(columns=DAMAGE_COLUMNS)

    out = pd.DataFrame(
        {
            "demo_file": demo_file,
            "attacker_id": _player_id_series(damages, ["attacker_steamid"], ["attacker_name"]),
            "attacker_name": _series_or_na(damages, ["attacker_name"]),
            "victim_id": _player_id_series(damages, ["victim_steamid"], ["victim_name"]),
            "victim_name": _series_or_na(damages, ["victim_name"]),
            "tick": pd.to_numeric(damages["tick"], errors="coerce"),
            "timestamp": _timestamp_from_tick(damages, tickrate),
            "round_num": _series_or_na(damages, ["round_num", "roundNum", "round"]),
            "weapon": _series_or_na(damages, ["weapon", "weapon_name", "weaponName"]),
            "hitgroup": _series_or_na(damages, ["hitgroup"]),
            "dmg_health": _numeric_series(damages, ["dmg_health"]),
            "dmg_health_real": _numeric_series(damages, ["dmg_health_real"]),
            "dmg_armor": _numeric_series(damages, ["dmg_armor"]),
        }
    )
    out = out.dropna(subset=["attacker_id", "victim_id", "tick"])
    return out.sort_values(["demo_file", "attacker_id", "tick"]).reset_index(drop=True)[DAMAGE_COLUMNS]


def _infer_hit_flags(shots: pd.DataFrame, damages: pd.DataFrame, hit_window_ticks: int) -> pd.Series:
    if shots.empty or damages.empty:
        return pd.Series([pd.NA] * len(shots), index=shots.index)

    damage_ticks_by_attacker: dict[str, list[int]] = {}
    for attacker_id, group in damages.groupby("attacker_id", dropna=True):
        ticks = pd.to_numeric(group["tick"], errors="coerce").dropna().astype(int).sort_values()
        damage_ticks_by_attacker[str(attacker_id)] = ticks.tolist()

    flags: list[bool] = []
    for _, shot in shots.iterrows():
        player_id = str(shot["player_id"])
        shot_tick = int(shot["tick"])
        damage_ticks = damage_ticks_by_attacker.get(player_id, [])
        idx = bisect.bisect_left(damage_ticks, shot_tick)
        is_hit = idx < len(damage_ticks) and damage_ticks[idx] <= shot_tick + hit_window_ticks
        flags.append(is_hit)
    return pd.Series(flags, index=shots.index)


def _extract_shots(
    raw_shots: pd.DataFrame,
    damages: pd.DataFrame,
    demo_file: str,
    tickrate: int,
    hit_window_ticks: int,
) -> pd.DataFrame:
    if raw_shots.empty or "tick" not in raw_shots.columns:
        return pd.DataFrame(columns=SHOTS_COLUMNS)

    shots = pd.DataFrame(
        {
            "demo_file": demo_file,
            "player_id": _player_id_series(raw_shots, ["player_steamid", "steamid"], ["player_name", "name"]),
            "player_name": _series_or_na(raw_shots, ["player_name", "name"]),
            "tick": pd.to_numeric(raw_shots["tick"], errors="coerce"),
            "timestamp": _timestamp_from_tick(raw_shots, tickrate),
            "round_num": _series_or_na(raw_shots, ["round_num", "roundNum", "round"]),
            "weapon": _series_or_na(raw_shots, ["weapon", "weapon_name", "weaponName"]),
            "ammo_before": _series_or_na(raw_shots, ["ammo_before"]),
            "ammo_after": _series_or_na(
                raw_shots,
                ["ammo_after", "ammo_in_magazine", "ammo_in_clip", "clip_ammo", "ammo_clip"],
            ),
        }
    )
    shots = shots.dropna(subset=["player_id", "tick"]).sort_values(
        ["demo_file", "player_id", "tick"]
    ).reset_index(drop=True)
    if shots.empty:
        return pd.DataFrame(columns=SHOTS_COLUMNS)

    shots["shot_index"] = shots.groupby(["demo_file", "player_id"], dropna=False).cumcount()
    shots["is_hit"] = _infer_hit_flags(shots, damages, hit_window_ticks)
    shots["is_hit_source"] = "damage_window" if not damages.empty else pd.NA
    return shots[SHOTS_COLUMNS]


def _validate_table(name: str, df: pd.DataFrame) -> list[str]:
    warnings: list[str] = []
    if df.empty:
        warnings.append(f"{name} table is empty")
        return warnings

    if name == "aim":
        if ((df["yaw"] < -180.0) | (df["yaw"] > 180.0)).any():
            warnings.append("aim yaw has values outside [-180, 180]")
        if ((df["pitch"] < -90.0) | (df["pitch"] > 90.0)).any():
            warnings.append("aim pitch has values outside [-90, 90]")

    if "timestamp" in df.columns and "player_id" in df.columns:
        for (demo_file, player_id), group in df.groupby(["demo_file", "player_id"], dropna=False):
            timestamps = pd.to_numeric(group["timestamp"], errors="coerce")
            if (timestamps.diff().dropna() < 0).any():
                warnings.append(f"{name} timestamps decrease for {demo_file}/{player_id}")
                break
    return warnings


def _extract_single_demo(
    demo_path: Path, tick_step: int, hit_window_ticks: int
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    demo = _parse_demo(demo_path)
    demo_file = demo_path.name
    tickrate = int(getattr(demo, "tickrate", 128) or 128)

    ticks = _to_pandas(getattr(demo, "ticks", None))
    raw_shots = _to_pandas(getattr(demo, "shots", None))
    raw_damages = _to_pandas(getattr(demo, "damages", None))

    damages = _standardize_damages(raw_damages, demo_file, tickrate)
    aim = _extract_aim(ticks, demo_file, tickrate, tick_step)
    movement = _extract_movement(ticks, demo_file, tickrate, tick_step)
    shots = _extract_shots(raw_shots, damages, demo_file, tickrate, hit_window_ticks)
    return aim, shots, movement, damages


def main() -> None:
    args = parse_args()
    configure_logging(args.log_level)
    config = load_config(args.config)

    input_dir = (args.input_dir or config.directories.demos_extracted).resolve()
    output_dir = (args.output_dir or config.directories.parsed_micro).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    demos = sorted(input_dir.glob("*.dem"))
    if args.limit is not None:
        demos = demos[: max(args.limit, 0)]

    if not demos:
        LOGGER.warning("No .dem files found in %s", input_dir)
        return

    LOGGER.info("Extracting micro events from %d demos.", len(demos))
    all_aim: list[pd.DataFrame] = []
    all_shots: list[pd.DataFrame] = []
    all_movement: list[pd.DataFrame] = []
    all_damages: list[pd.DataFrame] = []
    errors: list[dict[str, Any]] = []

    for demo_path in tqdm(demos, desc="Extracting micro events"):
        try:
            aim, shots, movement, damages = _extract_single_demo(
                demo_path=demo_path,
                tick_step=max(args.tick_step, 1),
                hit_window_ticks=max(args.hit_window_ticks, 0),
            )
            all_aim.append(aim)
            all_shots.append(shots)
            all_movement.append(movement)
            all_damages.append(damages)

            player_count = pd.concat(
                [aim[["player_id"]], movement[["player_id"]], shots[["player_id"]]],
                ignore_index=True,
            )["player_id"].dropna().nunique()
            LOGGER.info(
                "%s | players=%d aim_rows=%d shots=%d movement_rows=%d damages=%d",
                demo_path.name,
                player_count,
                len(aim),
                len(shots),
                len(movement),
                len(damages),
            )
        except Exception as err:
            LOGGER.exception("Failed to extract micro events from %s", demo_path.name)
            errors.append(
                {
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                    "demo_file": demo_path.name,
                    "error": str(err),
                }
            )

    aim_df = pd.concat(all_aim, ignore_index=True) if all_aim else pd.DataFrame(columns=AIM_COLUMNS)
    shots_df = pd.concat(all_shots, ignore_index=True) if all_shots else pd.DataFrame(columns=SHOTS_COLUMNS)
    movement_df = (
        pd.concat(all_movement, ignore_index=True) if all_movement else pd.DataFrame(columns=MOVEMENT_COLUMNS)
    )
    damages_df = pd.concat(all_damages, ignore_index=True) if all_damages else pd.DataFrame(columns=DAMAGE_COLUMNS)

    write_parquet(aim_df, output_dir / "aim.parquet")
    write_parquet(shots_df, output_dir / "shots.parquet")
    write_parquet(movement_df, output_dir / "movement.parquet")
    write_parquet(damages_df, output_dir / "damages.parquet")

    for table_name, table in [("aim", aim_df), ("shots", shots_df), ("movement", movement_df)]:
        for warning in _validate_table(table_name, table):
            LOGGER.warning("Sanity check: %s", warning)

    if errors:
        errors_df = pd.DataFrame(errors)
        write_parquet(errors_df, config.directories.metadata / "micro_extract_errors.parquet")
        errors_df.to_csv(config.directories.metadata / "micro_extract_errors.csv", index=False)
        LOGGER.warning("Micro extraction finished with %d errors.", len(errors))
    else:
        LOGGER.info("Micro extraction finished without errors.")

    LOGGER.info("Saved micro parquet files to %s", output_dir)


if __name__ == "__main__":
    main()

