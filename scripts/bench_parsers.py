"""Wall-clock benchmark: awpy vs demoparser2 for the data we actually need.

Fingerprinting needs, per demo: kill events, shot events, tick-level
positions + view angles, and damage events. We time each parser doing
the equivalent work on the same demos so the comparison is apples-to-
apples (not "awpy full parse" vs "demoparser2 one event").

Run on a few already-downloaded demos of varying size.
"""
from __future__ import annotations

import gc
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DEMOS_DIR = ROOT / "data" / "benchmark" / "demos"

# A small, a medium, and a large demo if available.
SAMPLE_STEMS = [
    "faze-vs-spirit-dust2",
    "spirit-vs-falcons-m2-nuke",
    "spirit-vs-falcons-m1-dust2",
]

TICK_PROPS = ["X", "Y", "Z", "health", "team_name"]


def time_awpy(demo_path: Path) -> dict:
    from awpy import Demo

    t0 = time.perf_counter()
    demo = Demo(path=demo_path, verbose=False)
    demo.parse(player_props=TICK_PROPS)
    elapsed = time.perf_counter() - t0

    def _rows(name: str) -> int:
        obj = getattr(demo, name, None)
        if obj is None:
            return 0
        try:
            return len(obj)
        except Exception:
            return -1

    return {
        "parser": "awpy",
        "seconds": elapsed,
        "kills": _rows("kills"),
        "shots": _rows("shots"),
        "ticks": _rows("ticks"),
        "damages": _rows("damages"),
    }


def time_demoparser2(demo_path: Path) -> dict:
    from demoparser2 import DemoParser

    t0 = time.perf_counter()
    parser = DemoParser(str(demo_path))
    # Equivalent data pulls:
    kills = parser.parse_event("player_death", player=["name", "steamid"])
    shots = parser.parse_event("weapon_fire", player=["name", "steamid"])
    hurt = parser.parse_event("player_hurt", player=["name", "steamid"])
    # Tick props — the expensive bit, same columns as awpy.
    ticks = parser.parse_ticks(["X", "Y", "Z", "health", "team_num"])
    elapsed = time.perf_counter() - t0

    def _rows(df) -> int:
        try:
            return len(df)
        except Exception:
            return -1

    return {
        "parser": "demoparser2",
        "seconds": elapsed,
        "kills": _rows(kills),
        "shots": _rows(shots),
        "ticks": _rows(ticks),
        "damages": _rows(hurt),
    }


def main() -> int:
    demos = []
    for stem in SAMPLE_STEMS:
        p = DEMOS_DIR / f"{stem}.dem"
        if p.exists():
            demos.append(p)
    if not demos:
        print(f"no sample demos found in {DEMOS_DIR}")
        return 1

    print(f"{'demo':<32} {'parser':<12} {'sec':>7} {'kills':>7} {'shots':>7} {'ticks':>10} {'dmg':>7}")
    print("-" * 90)
    totals = {"awpy": 0.0, "demoparser2": 0.0}
    for demo in demos:
        size_mb = demo.stat().st_size / 1024 / 1024
        for fn in (time_awpy, time_demoparser2):
            gc.collect()
            try:
                r = fn(demo)
            except Exception as err:
                print(f"{demo.stem[:32]:<32} {fn.__name__:<12} FAILED: {err}")
                continue
            totals[r["parser"]] += r["seconds"]
            print(
                f"{(demo.stem[:30] + f' {size_mb:.0f}MB')[:32]:<32} "
                f"{r['parser']:<12} {r['seconds']:>7.1f} "
                f"{r['kills']:>7} {r['shots']:>7} {r['ticks']:>10} {r['damages']:>7}"
            )
        print()

    print("=" * 90)
    print(f"TOTAL awpy:        {totals['awpy']:.1f}s")
    print(f"TOTAL demoparser2: {totals['demoparser2']:.1f}s")
    if totals["demoparser2"] > 0:
        ratio = totals["awpy"] / totals["demoparser2"]
        faster = "demoparser2" if ratio > 1 else "awpy"
        print(f"  {faster} is {max(ratio, 1/ratio):.2f}x faster")
    return 0


if __name__ == "__main__":
    sys.exit(main())
