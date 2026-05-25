"""Per-player tick-position extraction for the heatmap UI.

Re-parses a stored .dem via awpy (the same parser the analyze pipeline
uses), downsamples positions to ~1 sample/sec per player, and caches the
result on disk so subsequent requests are cheap.

We deliberately do NOT persist positions into Postgres — even
downsampled, 10 players * 30 rounds * 90 sec * ~25 fingerprints/match
quickly outgrows a relational schema. A parquet file per match is the
right shape: write-once, mmap-cheap, ~1-3 MB per bo3.

Cache layout: data/cache/positions/<match_id>.parquet  (one file per
match, all 10 players inside).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

LOGGER = logging.getLogger(__name__)

CACHE_ROOT = Path("data/cache/positions")
# 64-tick demos at every 64th tick = ~1 sample/sec per player.
DEFAULT_DOWNSAMPLE_EVERY = 64


@dataclass(frozen=True)
class PositionPoint:
    tick: int
    round_num: int
    side: str  # "ct" / "t" / "unknown"
    x: float
    y: float
    account_external_id: str
    display_name: str | None


def _cache_path(match_external_id: str) -> Path:
    safe = match_external_id.replace("/", "_").replace("\\", "_")
    return CACHE_ROOT / f"{safe}.parquet"


def _normalize_side(value: Any) -> str:
    if value is None or pd.isna(value):
        return "unknown"
    text = str(value).strip().lower()
    if text in ("ct", "counterterrorist", "counter-terrorist"):
        return "ct"
    if text in ("t", "terrorist", "tr"):
        return "t"
    return text or "unknown"


def extract_positions(
    demo_path: Path,
    *,
    downsample_every: int = DEFAULT_DOWNSAMPLE_EVERY,
) -> pd.DataFrame:
    """Parse a .dem and return positions DataFrame.

    Returns one row per (tick, player), downsampled to one row every
    `downsample_every` ticks (default ~1/sec at 64-tick demos).

    Columns: tick, round_num, side, x, y, steamid, name.
    """
    from utils.awpy_adapter import parse_demo_with_awpy

    parsed = parse_demo_with_awpy(
        demo_path=demo_path,
        parse_ticks=True,
        tick_player_props=["X", "Y", "Z", "team_name", "side"],
        verbose=False,
    )
    ticks = parsed.ticks
    if ticks.empty:
        return pd.DataFrame(columns=["tick", "round_num", "side", "x", "y", "steamid", "name"])

    # Column name varies by awpy version — pick the first hit.
    def _pick(df: pd.DataFrame, candidates: list[str]) -> str | None:
        for c in candidates:
            if c in df.columns:
                return c
        return None

    tick_col = _pick(ticks, ["tick"])
    x_col = _pick(ticks, ["X", "x"])
    y_col = _pick(ticks, ["Y", "y"])
    name_col = _pick(ticks, ["name", "player_name"])
    steamid_col = _pick(ticks, ["steamid", "player_steamid"])
    side_col = _pick(ticks, ["side", "team_name", "team"])
    round_col = _pick(ticks, ["round_num", "roundNum", "round"])

    if not all([tick_col, x_col, y_col]):
        LOGGER.warning(
            "ticks frame missing required columns; available=%s",
            list(ticks.columns),
        )
        return pd.DataFrame(columns=["tick", "round_num", "side", "x", "y", "steamid", "name"])

    df = pd.DataFrame(
        {
            "tick": ticks[tick_col].astype("Int64"),
            "round_num": ticks[round_col].astype("Int64") if round_col else pd.Series([pd.NA] * len(ticks), dtype="Int64"),
            "side": [_normalize_side(v) for v in ticks[side_col]] if side_col else ["unknown"] * len(ticks),
            "x": ticks[x_col].astype(float),
            "y": ticks[y_col].astype(float),
            "steamid": ticks[steamid_col].astype("string") if steamid_col else pd.Series([pd.NA] * len(ticks), dtype="string"),
            "name": ticks[name_col].astype("string") if name_col else pd.Series([pd.NA] * len(ticks), dtype="string"),
        }
    )
    df = df.dropna(subset=["tick", "x", "y", "steamid"])
    # Downsample: keep every Nth tick.
    df = df[df["tick"].astype("int64") % downsample_every == 0].reset_index(drop=True)
    return df


def load_or_extract(
    *,
    match_external_id: str,
    demo_path: Path,
    downsample_every: int = DEFAULT_DOWNSAMPLE_EVERY,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Return positions DataFrame, hitting the parquet cache when present.

    On a cache miss this re-parses the source .dem (slow — several
    minutes — and held in memory by awpy). Callers should treat this
    function as expensive.
    """
    cache_file = _cache_path(match_external_id)
    if cache_file.exists() and not force_refresh:
        LOGGER.info("positions cache hit: %s", cache_file)
        return pd.read_parquet(cache_file)

    if not demo_path.exists():
        raise FileNotFoundError(
            f"source demo not found at {demo_path}; cannot extract positions"
        )

    LOGGER.info("positions cache miss; parsing %s", demo_path)
    df = extract_positions(demo_path, downsample_every=downsample_every)

    cache_file.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache_file, index=False)
    LOGGER.info("positions cached: %s (%d rows)", cache_file, len(df))
    return df
