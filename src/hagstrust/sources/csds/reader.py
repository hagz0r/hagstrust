"""Layout-agnostic CSDS reader.

Observed PureSkill.gg layout (confirmed via Kaggle file listing):
    <root>/csds/YYYY/MM/DD/<match_uuid>/<channel>
where <channel> is a parquet file WITHOUT a .parquet extension (e.g.
'header', 'player_vector', 'weapon_fire'). The folder name <match_uuid>
is the match identifier.

The reader walks <root> recursively, identifies match folders by
presence of a 'header' parquet, and yields uniform MatchChannels.
Also tolerates the older legacy layouts (with .parquet extension and
flat one-level structure) so this module survives a Kaggle re-release.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

CHANNELS_OF_INTEREST: tuple[str, ...] = (
    "player_vector",
    "player_personal",
    "weapon_fire",
    "player_status",
    "header",
)

# Files we treat as the marker for "this directory is a match" - the parquet
# is small (one row) and always present.
MATCH_MARKER_FILES = ("header", "header.parquet")


@dataclass(slots=True)
class MatchChannels:
    """One match's worth of parquet frames. Empty frames if missing on disk."""

    match_id: str
    player_vector: pd.DataFrame
    player_personal: pd.DataFrame
    weapon_fire: pd.DataFrame
    player_status: pd.DataFrame
    header: pd.DataFrame


def _find_channel_file(match_dir: Path, name: str) -> Path | None:
    """Return the parquet path for `name` inside `match_dir`.

    Handles three layouts: 'name', 'name.parquet', and a sub-dir 'name/'
    containing part-N.parquet (pyarrow dataset).
    """
    no_ext = match_dir / name
    with_ext = match_dir / f"{name}.parquet"
    if with_ext.exists():
        return with_ext
    if no_ext.exists() and no_ext.is_file():
        return no_ext
    if no_ext.exists() and no_ext.is_dir():
        # Pyarrow dataset folder
        parts = sorted(no_ext.glob("*.parquet"))
        if parts:
            return parts[0]  # caller may want all, but most layouts ship one
    return None


def _safe_read(path: Path | None) -> pd.DataFrame:
    if path is None:
        return pd.DataFrame()
    try:
        return pd.read_parquet(path)
    except Exception as err:
        print(f"  warn: read {path}: {err}")
        return pd.DataFrame()


def _iter_match_dirs(root: Path) -> Iterator[Path]:
    """Yield every directory that looks like a match folder.

    A match folder is one that contains a `header` (or `header.parquet`) file.
    Walks rglob so the deep csds/YYYY/MM/DD/<uuid>/ shape works without
    hard-coding the depth.
    """
    # Anchor on 'header' files - parquet, no extension. Each unique parent dir
    # is one match.
    seen: set[Path] = set()
    for marker in MATCH_MARKER_FILES:
        for p in root.rglob(marker):
            if not p.is_file():
                continue
            parent = p.parent
            if parent in seen:
                continue
            # Sanity: must be a parquet (PAR1 magic). Otherwise it's some
            # unrelated 'header' file (e.g. metadata).
            try:
                with p.open("rb") as fh:
                    magic = fh.read(4)
                if magic != b"PAR1":
                    continue
            except OSError:
                continue
            seen.add(parent)
            yield parent


def iter_matches(root: Path, *, limit: int | None = None) -> Iterator[MatchChannels]:
    """Yield MatchChannels for every match under `root`.

    The match_id is taken from the parent directory name (CSDS uses the
    Steam match UUID as the directory name).
    """
    root = Path(root)
    if not root.exists():
        raise FileNotFoundError(f"CSDS root not found: {root}")

    yielded = 0
    for match_dir in _iter_match_dirs(root):
        match_id = match_dir.name
        channels = MatchChannels(
            match_id=match_id,
            player_vector=_safe_read(_find_channel_file(match_dir, "player_vector")),
            player_personal=_safe_read(_find_channel_file(match_dir, "player_personal")),
            weapon_fire=_safe_read(_find_channel_file(match_dir, "weapon_fire")),
            player_status=_safe_read(_find_channel_file(match_dir, "player_status")),
            header=_safe_read(_find_channel_file(match_dir, "header")),
        )
        # Skip matches with no telemetry rows
        if channels.player_vector.empty:
            continue
        yield channels
        yielded += 1
        if limit and yielded >= limit:
            return
