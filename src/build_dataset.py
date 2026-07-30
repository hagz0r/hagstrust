from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any

import pandas as pd

from config import load_config
from utils.data_io import read_parquet_if_exists, write_parquet
from utils.logging_utils import configure_logging

LOGGER = logging.getLogger("build_dataset")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build player-match dataset from parsed CS2 demo parquet tables."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.json"),
        help="Path to JSON config file.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Logging level (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser.parse_args()


def _entity_key(steamid: Any, name: Any) -> str | None:
    if pd.notna(steamid):
        steamid_str = str(steamid).strip()
        if steamid_str:
            return f"s:{steamid_str}"
    if pd.notna(name):
        name_str = str(name).strip().lower()
        if name_str:
            return f"n:{name_str}"
    return None


def _attach_player_key(
    frame: pd.DataFrame, steamid_col: str, name_col: str, out_col: str = "player_key"
) -> pd.DataFrame:
    frame = frame.copy()
    steam_series = (
        frame[steamid_col]
        if steamid_col in frame.columns
        else pd.Series([pd.NA] * len(frame), index=frame.index)
    )
    name_series = (
        frame[name_col]
        if name_col in frame.columns
        else pd.Series([pd.NA] * len(frame), index=frame.index)
    )
    frame[out_col] = [
        _entity_key(steamid, name)
        for steamid, name in zip(steam_series, name_series)
    ]
    return frame


def _aggregate_metric(
    frame: pd.DataFrame,
    steamid_col: str,
    name_col: str,
    metric_name: str,
) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["demo_file", "match_key", "player_key", metric_name])
    keyed = _attach_player_key(frame, steamid_col=steamid_col, name_col=name_col)
    keyed = keyed.dropna(subset=["player_key"])
    if keyed.empty:
        return pd.DataFrame(columns=["demo_file", "match_key", "player_key", metric_name])
    return (
        keyed.groupby(["demo_file", "match_key", "player_key"], dropna=False)
        .size()
        .reset_index(name=metric_name)
    )


def main() -> None:
    args = parse_args()
    configure_logging(args.log_level)
    config = load_config(args.config)

    parsed_dir = config.directories.parsed
    players = read_parquet_if_exists(parsed_dir / "players.parquet")
    kills = read_parquet_if_exists(parsed_dir / "kills.parquet")
    shots = read_parquet_if_exists(parsed_dir / "shots.parquet")
    matches = read_parquet_if_exists(parsed_dir / "matches.parquet")

    if players.empty:
        LOGGER.error("players.parquet is empty or missing. Run parse_demos.py first.")
        return

    base = players[
        ["demo_file", "match_key", "match_id", "player_name", "player_steamid", "team_name", "rounds_played"]
    ].copy()
    base = base.drop_duplicates()
    base = _attach_player_key(base, steamid_col="player_steamid", name_col="player_name")
    base = base.dropna(subset=["player_key"])

    kills_agg = _aggregate_metric(
        frame=kills,
        steamid_col="attacker_steamid",
        name_col="attacker_name",
        metric_name="total_kills",
    )
    deaths_agg = _aggregate_metric(
        frame=kills,
        steamid_col="victim_steamid",
        name_col="victim_name",
        metric_name="total_deaths",
    )
    assists_agg = _aggregate_metric(
        frame=kills,
        steamid_col="assister_steamid",
        name_col="assister_name",
        metric_name="total_assists",
    )
    shots_agg = _aggregate_metric(
        frame=shots,
        steamid_col="shooter_steamid",
        name_col="shooter_name",
        metric_name="total_shots",
    )

    match_info = pd.DataFrame(
        columns=["demo_file", "match_key", "match_id", "map_name", "total_rounds"]
    )
    if not matches.empty:
        match_info = matches[
            ["demo_file", "match_key", "match_id", "map_name", "total_rounds"]
        ].drop_duplicates(subset=["demo_file", "match_key"])

    dataset = base.merge(
        kills_agg, on=["demo_file", "match_key", "player_key"], how="left"
    ).merge(
        deaths_agg, on=["demo_file", "match_key", "player_key"], how="left"
    ).merge(
        assists_agg, on=["demo_file", "match_key", "player_key"], how="left"
    ).merge(
        shots_agg, on=["demo_file", "match_key", "player_key"], how="left"
    ).merge(
        match_info, on=["demo_file", "match_key"], how="left", suffixes=("", "_match")
    )

    if "match_id_match" in dataset.columns:
        dataset["match_id"] = dataset["match_id"].fillna(dataset["match_id_match"])
        dataset = dataset.drop(columns=["match_id_match"])

    for metric in ["total_kills", "total_deaths", "total_assists", "total_shots"]:
        if metric not in dataset.columns:
            dataset[metric] = 0
        dataset[metric] = dataset[metric].fillna(0).astype(int)

    if "total_rounds" not in dataset.columns:
        dataset["total_rounds"] = pd.NA
    dataset["total_rounds"] = dataset["total_rounds"].fillna(dataset["rounds_played"])

    final_columns = [
        "demo_file",
        "match_key",
        "match_id",
        "player_name",
        "player_steamid",
        "team_name",
        "total_kills",
        "total_deaths",
        "total_assists",
        "total_shots",
        "total_rounds",
        "map_name",
    ]
    dataset = dataset[final_columns].drop_duplicates()

    duplicates = dataset.duplicated(
        subset=["demo_file", "match_key", "player_name", "player_steamid"]
    ).sum()
    if int(duplicates) > 0:
        LOGGER.warning("Detected %d duplicate player-match rows before dedupe.", int(duplicates))
        dataset = dataset.drop_duplicates(
            subset=["demo_file", "match_key", "player_name", "player_steamid"]
        )

    output_path = config.directories.datasets / "player_match_dataset.parquet"
    output_csv_path = config.directories.datasets / "player_match_dataset.csv"
    write_parquet(dataset, output_path)
    dataset.to_csv(output_csv_path, index=False)

    LOGGER.info("Saved dataset rows: %d", len(dataset))
    LOGGER.info("Saved parquet: %s", output_path)
    LOGGER.info("Saved csv: %s", output_csv_path)


if __name__ == "__main__":
    main()
