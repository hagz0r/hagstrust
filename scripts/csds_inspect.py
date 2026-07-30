"""Inspect a single PureSkill.gg CSDS match parquet layout.

Once the Kaggle dataset is downloaded to D:\hagstrust\datasets\csds_2023-11-23\,
run this to confirm the directory layout, table list, and column types we
care about (player_vector, player_personal, weapon_fire, header) before
writing the full converter.

Usage:
  & .venv/Scripts/python.exe scripts/csds_inspect.py [path-to-csds-root]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

DEFAULT_ROOT = Path("D:/hagstrust/datasets/csds_2023-11-23")


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_ROOT
    if not root.exists():
        print(f"ERROR: CSDS root not found at {root}", file=sys.stderr)
        return 1

    print(f"=== CSDS root: {root}")
    print()
    print("=== top-level layout (first 30 entries) ===")
    entries = list(root.iterdir())[:30]
    for e in entries:
        kind = "dir" if e.is_dir() else "file"
        size = f"{e.stat().st_size / 1024 / 1024:.1f} MB" if e.is_file() else ""
        print(f"  {kind:<4}  {e.name}  {size}")

    # CSDS layout we expect: one subdir per match, each with N channel parquets.
    # OR: per-channel parquet aggregating all matches.
    # Probe a few channel names.
    interesting = ["player_vector", "player_personal", "weapon_fire", "header", "player_status"]
    print()
    print("=== probing known channels ===")
    for ch in interesting:
        # Try several layout patterns
        candidates = [
            root / f"{ch}.parquet",
            root / ch,
            *list(root.glob(f"*/{ch}.parquet"))[:3],
            *list(root.rglob(f"{ch}.parquet"))[:3],
        ]
        found = next((c for c in candidates if c.exists()), None)
        if found is None:
            print(f"  {ch:<20}  NOT FOUND (looked under {root})")
            continue
        print(f"  {ch:<20}  -> {found.relative_to(root)}")
        try:
            if found.is_file():
                pf = pq.ParquetFile(found)
                print(f"      rows={pf.metadata.num_rows:,}  cols={pf.metadata.num_columns}")
                schema = pf.schema_arrow
                print("      columns:", ", ".join(schema.names[:25]))
                # Sample first row
                df = pd.read_parquet(found).head(1)
                print(f"      first row dtypes (subset): {dict(df.dtypes.head(10))}")
            else:
                # It's a directory — list children
                kids = sorted(found.iterdir())[:5]
                print(f"      directory with {len(list(found.iterdir()))} entries:")
                for k in kids:
                    print(f"        {k.name}")
        except Exception as err:
            print(f"      INSPECT FAILED: {err}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
