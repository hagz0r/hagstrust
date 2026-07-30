from __future__ import annotations

import argparse
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from tqdm import tqdm

from config import load_config
from utils.awpy_adapter import parse_demo_with_awpy
from utils.data_io import read_parquet_if_exists, write_parquet
from utils.logging_utils import configure_logging
from utils.validation import (
    validate_kill_death_reasonableness,
    validate_non_empty_parquet,
    validate_player_count,
    validate_round_scores,
)

LOGGER = logging.getLogger("parse_demos")

MATCH_COLUMNS = [
    "demo_file",
    "match_key",
    "match_id",
    "map_name",
    "total_rounds",
    "ct_rounds_won",
    "t_rounds_won",
    "players_detected",
    "kills_events",
    "parsed_at_utc",
]

PLAYERS_COLUMNS = [
    "demo_file",
    "match_key",
    "match_id",
    "player_name",
    "player_steamid",
    "team_name",
    "rounds_played",
]

KILLS_COLUMNS = [
    "demo_file",
    "match_key",
    "match_id",
    "tick",
    "round_num",
    "attacker_name",
    "attacker_steamid",
    "victim_name",
    "victim_steamid",
    "assister_name",
    "assister_steamid",
    "weapon",
    "is_headshot",
]

SHOTS_COLUMNS = [
    "demo_file",
    "match_key",
    "match_id",
    "tick",
    "round_num",
    "shooter_name",
    "shooter_steamid",
    "team_name",
    "weapon",
]

TICKS_COLUMNS = [
    "demo_file",
    "match_key",
    "match_id",
    "tick",
    "round_num",
    "player_name",
    "player_steamid",
    "team_name",
    "X",
    "Y",
    "Z",
    "health",
    "armor_value",
    "is_alive",
    "active_weapon_name",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Parse extracted CS2 demos into parquet.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.json"),
        help="Path to JSON config file.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional limit for number of demo files to parse.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite parsed outputs and tick files.",
    )
    parser.add_argument(
        "--no-ticks",
        action="store_true",
        help="Disable tick-level parquet output.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Logging level (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser.parse_args()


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


def _normalize_steamid(series: pd.Series) -> pd.Series:
    def normalize(value: Any) -> Any:
        if pd.isna(value):
            return pd.NA
        try:
            return str(int(value))
        except Exception:
            return str(value).strip()

    return series.map(normalize)


def _infer_match_id_from_name(name: str) -> str | None:
    match = re.search(r"\b(\d{6,})\b", name)
    if match:
        return match.group(1)
    return None


def _standardize_kills(
    raw_kills: pd.DataFrame, demo_file: str, match_key: str, match_id: str | None
) -> pd.DataFrame:
    if raw_kills.empty:
        return pd.DataFrame(columns=KILLS_COLUMNS)
    raw_kills = raw_kills.reset_index(drop=True)

    kills = pd.DataFrame(
        {
            "demo_file": demo_file,
            "match_key": match_key,
            "match_id": match_id,
            "tick": _series_or_na(raw_kills, ["tick"]),
            "round_num": _series_or_na(raw_kills, ["round_num", "roundNum", "round"]),
            "attacker_name": _series_or_na(
                raw_kills, ["attacker_name", "attackerName", "attacker"]
            ),
            "attacker_steamid": _normalize_steamid(
                _series_or_na(
                    raw_kills,
                    [
                        "attacker_steamid",
                        "attackerSteamID",
                        "attackerSteamid",
                        "attacker_steamID",
                    ],
                )
            ),
            "victim_name": _series_or_na(
                raw_kills, ["victim_name", "victimName", "victim"]
            ),
            "victim_steamid": _normalize_steamid(
                _series_or_na(
                    raw_kills,
                    ["victim_steamid", "victimSteamID", "victimSteamid", "victim_steamID"],
                )
            ),
            "assister_name": _series_or_na(
                raw_kills, ["assister_name", "assisterName", "assister"]
            ),
            "assister_steamid": _normalize_steamid(
                _series_or_na(
                    raw_kills,
                    [
                        "assister_steamid",
                        "assisterSteamID",
                        "assisterSteamid",
                        "assister_steamID",
                    ],
                )
            ),
            "weapon": _series_or_na(raw_kills, ["weapon", "weapon_name", "weaponName"]),
            "is_headshot": _series_or_na(
                raw_kills, ["is_headshot", "headshot", "isHeadshot", "is_hs"]
            ),
        }
    )
    return kills


def _standardize_shots(
    raw_shots: pd.DataFrame, demo_file: str, match_key: str, match_id: str | None
) -> pd.DataFrame:
    if raw_shots.empty:
        return pd.DataFrame(columns=SHOTS_COLUMNS)
    raw_shots = raw_shots.reset_index(drop=True)

    shots = pd.DataFrame(
        {
            "demo_file": demo_file,
            "match_key": match_key,
            "match_id": match_id,
            "tick": _series_or_na(raw_shots, ["tick"]),
            "round_num": _series_or_na(raw_shots, ["round_num", "roundNum", "round"]),
            "shooter_name": _series_or_na(
                raw_shots, ["name", "player_name", "shooter_name", "user_name", "attacker_name"]
            ),
            "shooter_steamid": _normalize_steamid(
                _series_or_na(
                    raw_shots, ["steamid", "player_steamid", "shooter_steamid", "user_steamid"]
                )
            ),
            "team_name": _series_or_na(raw_shots, ["team_name", "side", "team"]),
            "weapon": _series_or_na(raw_shots, ["weapon", "weapon_name", "weaponName"]),
        }
    )
    return shots


def _standardize_ticks(
    raw_ticks: pd.DataFrame, demo_file: str, match_key: str, match_id: str | None
) -> pd.DataFrame:
    if raw_ticks.empty:
        return pd.DataFrame(columns=TICKS_COLUMNS)
    raw_ticks = raw_ticks.reset_index(drop=True)

    ticks = pd.DataFrame(
        {
            "demo_file": demo_file,
            "match_key": match_key,
            "match_id": match_id,
            "tick": _series_or_na(raw_ticks, ["tick"]),
            "round_num": _series_or_na(raw_ticks, ["round_num", "roundNum", "round"]),
            "player_name": _series_or_na(raw_ticks, ["name", "player_name"]),
            "player_steamid": _normalize_steamid(
                _series_or_na(raw_ticks, ["steamid", "player_steamid"])
            ),
            "team_name": _series_or_na(raw_ticks, ["team_name", "side", "team"]),
            "X": _series_or_na(raw_ticks, ["X", "x"]),
            "Y": _series_or_na(raw_ticks, ["Y", "y"]),
            "Z": _series_or_na(raw_ticks, ["Z", "z"]),
            "health": _series_or_na(raw_ticks, ["health"]),
            "armor_value": _series_or_na(raw_ticks, ["armor_value", "armor"]),
            "is_alive": _series_or_na(raw_ticks, ["is_alive", "alive"]),
            "active_weapon_name": _series_or_na(
                raw_ticks, ["active_weapon_name", "active_weapon", "weapon"]
            ),
        }
    )
    return ticks


def _build_players(
    demo_file: str,
    match_key: str,
    match_id: str | None,
    ticks_df: pd.DataFrame,
    kills_df: pd.DataFrame,
    shots_df: pd.DataFrame,
) -> pd.DataFrame:
    if not ticks_df.empty:
        base = ticks_df[
            ["player_name", "player_steamid", "team_name", "round_num"]
        ].copy()
        base = base.dropna(subset=["player_name", "player_steamid"], how="all")
        grouped = (
            base.groupby(
                ["player_name", "player_steamid", "team_name"], dropna=False
            )["round_num"]
            .nunique()
            .reset_index(name="rounds_played")
        )
        grouped.insert(0, "match_id", match_id)
        grouped.insert(0, "match_key", match_key)
        grouped.insert(0, "demo_file", demo_file)
        return grouped[PLAYERS_COLUMNS]

    records: list[dict[str, Any]] = []
    for _, row in kills_df.iterrows():
        records.append(
            {
                "player_name": row.get("attacker_name"),
                "player_steamid": row.get("attacker_steamid"),
                "team_name": None,
            }
        )
        records.append(
            {
                "player_name": row.get("victim_name"),
                "player_steamid": row.get("victim_steamid"),
                "team_name": None,
            }
        )
        records.append(
            {
                "player_name": row.get("assister_name"),
                "player_steamid": row.get("assister_steamid"),
                "team_name": None,
            }
        )
    for _, row in shots_df.iterrows():
        records.append(
            {
                "player_name": row.get("shooter_name"),
                "player_steamid": row.get("shooter_steamid"),
                "team_name": row.get("team_name"),
            }
        )

    if not records:
        return pd.DataFrame(columns=PLAYERS_COLUMNS)

    players = pd.DataFrame(records).dropna(subset=["player_name", "player_steamid"], how="all")
    players = players.drop_duplicates()
    players["rounds_played"] = pd.NA
    players.insert(0, "match_id", match_id)
    players.insert(0, "match_key", match_key)
    players.insert(0, "demo_file", demo_file)
    return players[PLAYERS_COLUMNS]


def _build_match_row(
    demo_file: str,
    match_key: str,
    match_id: str | None,
    header: dict[str, Any],
    rounds_df: pd.DataFrame,
    players_df: pd.DataFrame,
    kills_df: pd.DataFrame,
) -> dict[str, Any]:
    rounds_column = _first_existing_column(rounds_df, ["round_num", "roundNum", "round"])
    winner_column = _first_existing_column(rounds_df, ["winner", "winning_side"])
    total_rounds = int(rounds_df[rounds_column].nunique()) if rounds_column else len(rounds_df)

    ct_rounds_won = 0
    t_rounds_won = 0
    if winner_column is not None:
        winners = rounds_df[winner_column].astype(str).str.upper()
        ct_rounds_won = int((winners == "CT").sum())
        t_rounds_won = int((winners == "T").sum())

    map_name = header.get("map_name") or header.get("mapName")

    if players_df.empty:
        n_players = 0
    elif players_df["player_steamid"].notna().any():
        n_players = int(players_df["player_steamid"].dropna().nunique())
    else:
        n_players = int(players_df["player_name"].dropna().nunique())

    return {
        "demo_file": demo_file,
        "match_key": match_key,
        "match_id": match_id,
        "map_name": map_name,
        "total_rounds": total_rounds,
        "ct_rounds_won": ct_rounds_won,
        "t_rounds_won": t_rounds_won,
        "players_detected": n_players,
        "kills_events": int(len(kills_df)),
        "parsed_at_utc": datetime.now(UTC).isoformat(),
    }


def _load_demo_metadata_lookup(metadata_dir: Path) -> dict[str, dict[str, Any]]:
    download_manifest = read_parquet_if_exists(metadata_dir / "download_manifest.parquet")
    extract_manifest = read_parquet_if_exists(metadata_dir / "extract_manifest.parquet")
    lookup: dict[str, dict[str, Any]] = {}

    if not download_manifest.empty and not extract_manifest.empty:
        merged = extract_manifest.merge(
            download_manifest,
            left_on="source_archive",
            right_on="archive_file",
            how="left",
        )
        for _, row in merged.iterrows():
            demo_file = row.get("demo_file")
            if not demo_file:
                continue
            lookup[str(demo_file)] = {
                "match_id": row.get("match_id"),
                "player_hint": row.get("player"),
                "source_url": row.get("source_url"),
            }

    if not download_manifest.empty:
        for _, row in download_manifest.iterrows():
            archive_file = row.get("archive_file")
            if not archive_file:
                continue
            archive_file = str(archive_file)
            if archive_file.lower().endswith(".dem"):
                lookup.setdefault(
                    archive_file,
                    {
                        "match_id": row.get("match_id"),
                        "player_hint": row.get("player"),
                        "source_url": row.get("source_url"),
                    },
                )
    return lookup


def main() -> None:
    args = parse_args()
    configure_logging(args.log_level)
    config = load_config(args.config)

    overwrite = bool(args.overwrite or config.parse.overwrite)
    parse_ticks = bool(config.parse.parse_ticks and not args.no_ticks)
    tick_props = config.parse.tick_player_props if parse_ticks else None

    demos = sorted(config.directories.demos_extracted.glob("*.dem"))
    if args.limit is not None:
        demos = demos[: max(args.limit, 0)]

    if not demos:
        LOGGER.warning("No extracted demo files found in %s", config.directories.demos_extracted)
        return

    LOGGER.info("Found %d demos for parsing.", len(demos))
    metadata_lookup = _load_demo_metadata_lookup(config.directories.metadata)

    match_rows: list[dict[str, Any]] = []
    players_frames: list[pd.DataFrame] = []
    kills_frames: list[pd.DataFrame] = []
    shots_frames: list[pd.DataFrame] = []
    parse_errors: list[dict[str, Any]] = []

    tick_dir = config.directories.parsed / "ticks"
    tick_dir.mkdir(parents=True, exist_ok=True)

    for demo_path in tqdm(demos, desc="Parsing demos"):
        demo_file = demo_path.name
        match_key = demo_path.stem
        match_id = metadata_lookup.get(demo_file, {}).get("match_id") or _infer_match_id_from_name(
            demo_path.stem
        )

        try:
            parsed = parse_demo_with_awpy(
                demo_path=demo_path,
                parse_ticks=parse_ticks,
                tick_player_props=tick_props,
                events=config.parse.events,
                verbose=False,
            )
            kills_df = _standardize_kills(parsed.kills, demo_file, match_key, match_id)
            shots_df = _standardize_shots(parsed.shots, demo_file, match_key, match_id)
            ticks_df = _standardize_ticks(parsed.ticks, demo_file, match_key, match_id)
            players_df = _build_players(
                demo_file=demo_file,
                match_key=match_key,
                match_id=match_id,
                ticks_df=ticks_df,
                kills_df=kills_df,
                shots_df=shots_df,
            )
            match_row = _build_match_row(
                demo_file=demo_file,
                match_key=match_key,
                match_id=match_id,
                header=parsed.header,
                rounds_df=parsed.rounds,
                players_df=players_df,
                kills_df=kills_df,
            )
            match_rows.append(match_row)
            players_frames.append(players_df)
            kills_frames.append(kills_df)
            shots_frames.append(shots_df)

            if parse_ticks and not ticks_df.empty:
                tick_out = tick_dir / f"ticks_{demo_path.stem}.parquet"
                if tick_out.exists() and not overwrite:
                    LOGGER.info("Tick parquet exists, skipped: %s", tick_out.name)
                else:
                    write_parquet(ticks_df, tick_out)

            LOGGER.info(
                "Parsed %s | rounds=%s players=%s kills=%s shots=%s",
                demo_file,
                match_row["total_rounds"],
                match_row["players_detected"],
                len(kills_df),
                len(shots_df),
            )
        except Exception as err:
            LOGGER.exception("Failed parsing %s", demo_file)
            parse_errors.append(
                {
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                    "demo_file": demo_file,
                    "match_key": match_key,
                    "error": str(err),
                }
            )

    matches_df = pd.DataFrame(match_rows, columns=MATCH_COLUMNS)
    players_df = (
        pd.concat(players_frames, ignore_index=True) if players_frames else pd.DataFrame(columns=PLAYERS_COLUMNS)
    )
    kills_df = (
        pd.concat(kills_frames, ignore_index=True) if kills_frames else pd.DataFrame(columns=KILLS_COLUMNS)
    )
    shots_df = (
        pd.concat(shots_frames, ignore_index=True) if shots_frames else pd.DataFrame(columns=SHOTS_COLUMNS)
    )

    matches_path = config.directories.parsed / "matches.parquet"
    players_path = config.directories.parsed / "players.parquet"
    kills_path = config.directories.parsed / "kills.parquet"
    shots_path = config.directories.parsed / "shots.parquet"

    write_parquet(matches_df, matches_path)
    write_parquet(players_df, players_path)
    write_parquet(kills_df, kills_path)
    write_parquet(shots_df, shots_path)

    LOGGER.info("Saved %s", matches_path)
    LOGGER.info("Saved %s", players_path)
    LOGGER.info("Saved %s", kills_path)
    LOGGER.info("Saved %s", shots_path)

    for warning in validate_player_count(players_df):
        LOGGER.warning("Sanity check: %s", warning)
    for warning in validate_round_scores(matches_df):
        LOGGER.warning("Sanity check: %s", warning)
    for warning in validate_kill_death_reasonableness(matches_df, kills_df):
        LOGGER.warning("Sanity check: %s", warning)

    for output_path in [matches_path, players_path, kills_path, shots_path]:
        issue = validate_non_empty_parquet(output_path)
        if issue:
            LOGGER.warning("Sanity check: %s", issue)

    if parse_errors:
        errors_df = pd.DataFrame(parse_errors)
        errors_path = config.directories.metadata / "parse_errors.parquet"
        errors_csv_path = config.directories.metadata / "parse_errors.csv"
        write_parquet(errors_df, errors_path)
        errors_df.to_csv(errors_csv_path, index=False)
        LOGGER.warning("Parsing finished with %d errors.", len(parse_errors))
        LOGGER.warning("Saved parse errors: %s", errors_path)
    else:
        LOGGER.info("Parsing finished without errors.")


if __name__ == "__main__":
    main()
