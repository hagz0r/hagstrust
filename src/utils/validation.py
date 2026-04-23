from __future__ import annotations

from pathlib import Path

import pandas as pd


def validate_player_count(players_df: pd.DataFrame) -> list[str]:
    warnings: list[str] = []
    if players_df.empty:
        warnings.append("players table is empty")
        return warnings

    grouped = players_df.groupby(["demo_file", "match_key"], dropna=False)
    for (demo_file, match_key), group in grouped:
        steamids = group["player_steamid"].dropna().astype(str).unique().tolist()
        if steamids:
            n_players = len(steamids)
        else:
            n_players = group["player_name"].dropna().astype(str).nunique()
        if n_players < 2 or n_players > 20:
            warnings.append(
                f"{demo_file} ({match_key}) unusual player count: {n_players}"
            )
    return warnings


def validate_round_scores(matches_df: pd.DataFrame) -> list[str]:
    warnings: list[str] = []
    if matches_df.empty:
        warnings.append("matches table is empty")
        return warnings

    for _, row in matches_df.iterrows():
        total_rounds = int(row.get("total_rounds", 0) or 0)
        ct_rounds = int(row.get("ct_rounds_won", 0) or 0)
        t_rounds = int(row.get("t_rounds_won", 0) or 0)
        if total_rounds > 0 and ct_rounds + t_rounds > total_rounds:
            warnings.append(
                f"{row.get('demo_file')} inconsistent rounds: "
                f"ct({ct_rounds}) + t({t_rounds}) > total({total_rounds})"
            )
    return warnings


def validate_kill_death_reasonableness(
    matches_df: pd.DataFrame, kills_df: pd.DataFrame
) -> list[str]:
    warnings: list[str] = []
    if matches_df.empty or kills_df.empty:
        return warnings

    kills_per_match = kills_df.groupby(["demo_file", "match_key"]).size().reset_index(
        name="kills_count"
    )
    merged = matches_df.merge(
        kills_per_match, on=["demo_file", "match_key"], how="left"
    ).fillna({"kills_count": 0})

    for _, row in merged.iterrows():
        total_rounds = int(row.get("total_rounds", 0) or 0)
        kills_count = int(row.get("kills_count", 0) or 0)
        theoretical_max = max(total_rounds * 12, 1)
        if kills_count > theoretical_max:
            warnings.append(
                f"{row.get('demo_file')} too many kills ({kills_count}) "
                f"for total_rounds={total_rounds}"
            )
    return warnings


def validate_non_empty_parquet(path: Path) -> str | None:
    if not path.exists():
        return f"missing parquet output: {path}"
    frame = pd.read_parquet(path)
    if frame.empty:
        return f"empty parquet output: {path}"
    return None

