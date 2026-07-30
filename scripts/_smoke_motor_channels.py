"""Smoke-test extract_round_motor_tensors on one demo."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.adapters.cs2.adapter import PLAYER_PROPS
from hagstrust.ml.motor_channels import (
    CHANNEL_NAMES,
    NUM_CHANNELS,
    extract_round_motor_tensors,
)
from utils.awpy_adapter import parse_demo_with_awpy

DEMO = ROOT / "data" / "benchmark" / "demos" / "spirit-vs-falcons-m1-dust2.dem"


def main() -> int:
    if not DEMO.exists():
        print(f"missing: {DEMO}", file=sys.stderr)
        return 1

    print(f"parsing {DEMO.name}...", flush=True)
    t0 = time.perf_counter()
    parsed = parse_demo_with_awpy(
        demo_path=DEMO,
        parse_ticks=True,
        tick_player_props=PLAYER_PROPS,
        verbose=False,
    )
    print(f"  parsed in {time.perf_counter() - t0:.1f}s", flush=True)
    print(f"  ticks: {len(parsed.ticks)}, shots: {len(parsed.shots)}, "
          f"rounds: {len(parsed.rounds)}, header tick_rate: "
          f"{parsed.header.get('tick_rate')}")
    print(f"  ticks columns: {sorted(parsed.ticks.columns)[:30]}")
    print(f"  rounds columns: {sorted(parsed.rounds.columns) if not parsed.rounds.empty else '(empty)'}")
    print()

    t0 = time.perf_counter()
    segments = extract_round_motor_tensors(parsed)
    elapsed = time.perf_counter() - t0
    print(f"extracted {len(segments)} (player, round) segments in {elapsed:.1f}s")
    if not segments:
        print("  WARNING: zero segments. Investigate columns above.", flush=True)
        return 2

    # Sample stats
    by_player: dict[str, int] = {}
    for seg in segments:
        by_player[seg["steamid"]] = by_player.get(seg["steamid"], 0) + 1
    print(f"  unique players: {len(by_player)}; segments/player range: "
          f"{min(by_player.values())} - {max(by_player.values())}")

    # First segment dump
    s0 = segments[0]
    arr = s0["tensor"]
    print(f"\nfirst segment: steamid={s0['steamid']}, round={s0['round_num']}, "
          f"raw_length={s0['raw_length']}, tensor.shape={arr.shape}")
    print(f"  channel ranges:")
    for i, name in enumerate(CHANNEL_NAMES):
        ch = arr[i, :s0["raw_length"]]
        print(f"    {name:>10}  min={ch.min():+8.3f}  max={ch.max():+8.3f}  "
              f"mean={ch.mean():+8.3f}  std={ch.std():8.3f}")

    # Sanity checks
    print("\nsanity:")
    print(f"  NUM_CHANNELS expected={NUM_CHANNELS}, got={arr.shape[0]}: "
          f"{'OK' if arr.shape[0] == NUM_CHANNELS else 'FAIL'}")
    print(f"  d_yaw bounded |.| <= 180: "
          f"{'OK' if np.abs(arr[0]).max() <= 180.001 else 'FAIL'}")
    print(f"  speed non-negative: "
          f"{'OK' if arr[4].min() >= -0.001 else 'FAIL'}")
    print(f"  firing in {{0,1}}: "
          f"{'OK' if set(np.unique(arr[6])).issubset({0.0, 1.0}) else 'FAIL'}")

    total_firings = sum(seg["tensor"][6].sum() for seg in segments)
    print(f"\n  total firing flags across all segments: {int(total_firings)}")
    print(f"  shots in demo: {len(parsed.shots)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
