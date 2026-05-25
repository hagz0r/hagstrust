"""Quick inspector for data/parsed/ parquet files — used to diagnose
the m1-mirage 0-kills-everywhere bug in the dataset CSV."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PARSED = ROOT / "data" / "parsed"


def main() -> int:
    for name in ["matches", "players", "kills", "shots"]:
        path = PARSED / f"{name}.parquet"
        if not path.exists():
            print(f"[MISS] {path}")
            continue
        df = pd.read_parquet(path)
        print(f"\n=== {name}.parquet ===  rows={len(df)} cols={list(df.columns)}")
        if name == "matches":
            print(df.head(10).to_string())
        elif name == "kills" and not df.empty:
            print("kills by demo_file / match_key (sum, distinct killers, distinct victims):")
            grouping_col = "demo_file" if "demo_file" in df.columns else "match_key"
            grouped = df.groupby(grouping_col).agg(
                kills=("attacker_name", "size") if "attacker_name" in df.columns else (df.columns[0], "size"),
            )
            print(grouped.to_string())
            print(f"\nfirst 3 kill rows:\n{df.head(3).to_string()}")
        elif name == "players" and not df.empty:
            print(df.head(15).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
