"""Raw-vs-raw parser comparison.

`cross_parser_check.py` compared demoparser2's raw kill counts against
*our reconstructed* awpy counts (kpr * half_rounds, with int rounding).
The 1-2 delta we observed there could be either: real parser
disagreement, OR an artifact of the rate-storage formula. To find out
we need awpy's *raw* kill events, not the feature_sets reconstruction.

This script parses each demo with awpy directly, counts kills/deaths
per steamid64 the same way demoparser2 does, and reports any non-zero
delta. If awpy_raw == demoparser2_raw, the parsers fully agree and
all earlier non-zero deltas come from our storage formula.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from demoparser2 import DemoParser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from utils.awpy_adapter import parse_demo_with_awpy  # noqa: E402

DEMOS_DIR = ROOT / "data" / "benchmark" / "demos"
OUT = ROOT / "data" / "benchmark" / "cross_parser_raw.json"

DEMOS = [
    "faze-vs-spirit-dust2",
    "spirit-vs-falcons-m1-dust2",
    "spirit-vs-falcons-m2-nuke",
    "spirit-vs-liquid-train",
]


def awpy_raw_kd(demo_path: Path) -> dict[str, dict]:
    """Count kills + deaths per steamid64 from awpy's raw kills frame."""
    # Don't restrict events — awpy v2 needs round_officially_ended as a
    # required base event, and dropping ticks already shaves most of the
    # parse cost.
    parsed = parse_demo_with_awpy(
        demo_path=demo_path,
        parse_ticks=False,
        verbose=False,
    )
    kills_df = parsed.kills
    counts: dict[str, dict] = {}
    if kills_df.empty:
        return counts
    for row in kills_df.itertuples(index=False):
        attacker = getattr(row, "attacker_steamid", None)
        attacker_name = getattr(row, "attacker_name", None)
        victim = getattr(row, "victim_steamid", None)
        victim_name = getattr(row, "victim_name", None)
        if attacker and not _is_na(attacker) and str(attacker) != "0":
            aid = str(attacker)
            entry = counts.setdefault(aid, {"kills": 0, "deaths": 0, "name": attacker_name})
            entry["kills"] += 1
            if attacker_name and not _is_na(attacker_name):
                entry["name"] = str(attacker_name)
        if victim and not _is_na(victim):
            vid = str(victim)
            entry = counts.setdefault(vid, {"kills": 0, "deaths": 0, "name": victim_name})
            entry["deaths"] += 1
            if victim_name and not _is_na(victim_name):
                entry["name"] = str(victim_name)
    return counts


def dp2_raw_kd(demo_path: Path) -> dict[str, dict]:
    parser = DemoParser(str(demo_path))
    df = parser.parse_event("player_death", player=["name", "steamid"])
    counts: dict[str, dict] = {}
    for row in df.itertuples(index=False):
        attacker = getattr(row, "attacker_steamid", None)
        attacker_name = getattr(row, "attacker_name", None)
        victim = getattr(row, "user_steamid", None)
        victim_name = getattr(row, "user_name", None)
        if attacker and not _is_na(attacker) and str(attacker) != "0":
            aid = str(attacker)
            entry = counts.setdefault(aid, {"kills": 0, "deaths": 0, "name": attacker_name})
            entry["kills"] += 1
            if attacker_name and not _is_na(attacker_name):
                entry["name"] = str(attacker_name)
        if victim and not _is_na(victim):
            vid = str(victim)
            entry = counts.setdefault(vid, {"kills": 0, "deaths": 0, "name": victim_name})
            entry["deaths"] += 1
            if victim_name and not _is_na(victim_name):
                entry["name"] = str(victim_name)
    return counts


def _is_na(v) -> bool:
    try:
        if pd.isna(v):
            return True
    except Exception:
        pass
    try:
        return v != v
    except Exception:
        return False


def compare(awpy_counts: dict, dp2_counts: dict) -> list[dict]:
    all_ids = sorted(set(awpy_counts) | set(dp2_counts))
    rows: list[dict] = []
    for sid in all_ids:
        a = awpy_counts.get(sid)
        d = dp2_counts.get(sid)
        name = (a or d or {}).get("name") or sid
        a_k = a["kills"] if a else None
        a_d = a["deaths"] if a else None
        d_k = d["kills"] if d else None
        d_d = d["deaths"] if d else None
        rows.append(
            {
                "steamid": sid,
                "name": str(name) if name is not None else sid,
                "awpy_kills": a_k,
                "dp2_kills": d_k,
                "delta_kills": (a_k - d_k) if (a_k is not None and d_k is not None) else None,
                "awpy_deaths": a_d,
                "dp2_deaths": d_d,
                "delta_deaths": (a_d - d_d) if (a_d is not None and d_d is not None) else None,
            }
        )
    rows.sort(key=lambda r: (r["dp2_kills"] or 0), reverse=True)
    return rows


def main() -> int:
    summary = []
    for stem in DEMOS:
        demo_path = DEMOS_DIR / f"{stem}.dem"
        if not demo_path.exists():
            print(f"missing: {demo_path}", file=sys.stderr)
            continue
        print(f"\n=== {stem} ===", flush=True)
        print("  parsing awpy...", flush=True)
        awpy = awpy_raw_kd(demo_path)
        print(f"    -> {len(awpy)} steamids", flush=True)
        print("  parsing demoparser2...", flush=True)
        dp2 = dp2_raw_kd(demo_path)
        print(f"    -> {len(dp2)} steamids", flush=True)
        rows = compare(awpy, dp2)

        print(f"\n  {'name':>14} {'sid_tail':>8} {'awpy':>4}/{'dp2':>3}  {'dK':>3}  {'awpyD':>5}/{'dp2D':>4}  {'dD':>3}")
        print("  " + "-" * 60)
        for r in rows:
            sid_tail = r["steamid"][-6:] if r["steamid"] else "?"
            print(
                f"  {str(r['name'])[:14]:>14} {sid_tail:>8} "
                f"{str(r['awpy_kills']):>4}/{str(r['dp2_kills']):>3}  "
                f"{('+' + str(r['delta_kills'])) if r['delta_kills'] is not None and r['delta_kills'] >= 0 else str(r['delta_kills']):>3}  "
                f"{str(r['awpy_deaths']):>5}/{str(r['dp2_deaths']):>4}  "
                f"{('+' + str(r['delta_deaths'])) if r['delta_deaths'] is not None and r['delta_deaths'] >= 0 else str(r['delta_deaths']):>3}"
            )

        deltas_k = [abs(r["delta_kills"]) for r in rows if r["delta_kills"] is not None]
        deltas_d = [abs(r["delta_deaths"]) for r in rows if r["delta_deaths"] is not None]
        summary.append(
            {
                "demo": stem,
                "n_rows": len(rows),
                "max_abs_delta_kills": max(deltas_k) if deltas_k else 0,
                "max_abs_delta_deaths": max(deltas_d) if deltas_d else 0,
                "nonzero_kills": sum(1 for d in deltas_k if d > 0),
                "nonzero_deaths": sum(1 for d in deltas_d if d > 0),
                "rows": rows,
            }
        )

    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nsaved -> {OUT}")

    print("\n=== AGGREGATE (raw vs raw) ===")
    total_k = sum(s["nonzero_kills"] for s in summary)
    total_d = sum(s["nonzero_deaths"] for s in summary)
    max_k = max((s["max_abs_delta_kills"] for s in summary), default=0)
    max_d = max((s["max_abs_delta_deaths"] for s in summary), default=0)
    print(f"  nonzero kills deltas: {total_k}  max={max_k}")
    print(f"  nonzero deaths deltas: {total_d}  max={max_d}")
    if total_k == 0 and total_d == 0:
        print("  VERDICT: parsers fully agree. All earlier deltas were from our storage formula.")
    else:
        print("  VERDICT: real parser disagreement remains; inspect rows above.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
