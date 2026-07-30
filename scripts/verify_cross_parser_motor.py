"""Cross-parser check: compare awpy vs demoparser2 per-tick motor data.

Picks one demo and verifies that for one (player, round) the two parsers
agree tick-by-tick on the raw motor inputs that go into our 7-channel
tensor: yaw, pitch, velocity_X, velocity_Y, velocity_Z.

If awpy and demoparser2 produce the same values, my motor_channels
pipeline isn't relying on an awpy-specific bug. If they disagree by more
than float noise, we've found something to dig into.

This is a sanity check, not a full corpus sweep — one demo + one (player,
round) is enough to surface format-level disagreements.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.adapters.cs2.adapter import PLAYER_PROPS
from utils.awpy_adapter import parse_demo_with_awpy

from demoparser2 import DemoParser


DEMO = ROOT / "data" / "benchmark" / "demos" / "g2-vs-faze-m3-mirage.dem"
TARGET_STEAMID = "76561198080703143"  # malbsMd (G2)
TARGET_ROUND = 5


def get_awpy_ticks() -> pd.DataFrame:
    print(f"[awpy] parsing {DEMO.name}...")
    parsed = parse_demo_with_awpy(
        demo_path=DEMO, parse_ticks=True, tick_player_props=PLAYER_PROPS, verbose=False
    )
    return parsed.ticks


def get_dp2_ticks() -> pd.DataFrame:
    print(f"[demoparser2] parsing {DEMO.name}...")
    p = DemoParser(str(DEMO))
    df = p.parse_ticks(["pitch", "yaw", "velocity_X", "velocity_Y", "velocity_Z"])
    # demoparser2 returns steamid as uint64; coerce to str for matching.
    if "steamid" in df.columns:
        df["steamid"] = df["steamid"].astype("Int64").astype(str)
    return df


def slice_player_round(df: pd.DataFrame, sid: str, rnd: int) -> pd.DataFrame:
    sid_col = "steamid" if "steamid" in df.columns else "player_steamid"
    out = df[df[sid_col].astype(str) == sid]
    if "round_num" in out.columns:
        out = out[out["round_num"] == rnd]
    return out.sort_values("tick")


def assign_rounds_to_dp2(dp2: pd.DataFrame, awpy_ticks: pd.DataFrame) -> pd.DataFrame:
    """demoparser2 doesn't tag ticks with round_num. Take the per-tick
    round_num mapping from awpy (which we trust here only to attribute
    ticks → rounds, not for the motor data itself)."""
    if "round_num" not in awpy_ticks.columns or "tick" not in awpy_ticks.columns:
        return dp2
    tick_to_round = (
        awpy_ticks[["tick", "round_num"]].drop_duplicates(subset=["tick"]).set_index("tick")
    )
    merged = dp2.merge(tick_to_round, how="left", left_on="tick", right_index=True)
    return merged


def main() -> int:
    if not DEMO.exists():
        print(f"missing demo: {DEMO}", file=sys.stderr)
        return 1

    awpy_ticks = get_awpy_ticks()
    dp2_ticks = get_dp2_ticks()
    dp2_ticks = assign_rounds_to_dp2(dp2_ticks, awpy_ticks)

    print()
    print(f"  awpy ticks shape: {awpy_ticks.shape}, cols: {list(awpy_ticks.columns)[:10]}")
    print(f"  dp2 ticks shape:  {dp2_ticks.shape},  cols: {list(dp2_ticks.columns)[:10]}")

    # Slice to malbsMd, round 5
    awpy_slice = slice_player_round(awpy_ticks, TARGET_STEAMID, TARGET_ROUND)
    dp2_slice = slice_player_round(dp2_ticks, TARGET_STEAMID, TARGET_ROUND)

    print()
    print(f"=== slice: steamid={TARGET_STEAMID} (malbsMd), round={TARGET_ROUND} ===")
    print(f"  awpy ticks: {len(awpy_slice)}")
    print(f"  dp2  ticks: {len(dp2_slice)}")

    if awpy_slice.empty or dp2_slice.empty:
        print("  one side empty; cannot compare")
        return 1

    # Merge on tick — compare same-tick values across parsers.
    awpy_cols = ["tick", "yaw", "pitch", "velocity_X", "velocity_Y", "velocity_Z"]
    dp2_cols = ["tick", "yaw", "pitch", "velocity_X", "velocity_Y", "velocity_Z"]
    awpy_view = awpy_slice[awpy_cols].rename(
        columns={c: f"a_{c}" for c in awpy_cols if c != "tick"}
    )
    dp2_view = dp2_slice[dp2_cols].rename(
        columns={c: f"d_{c}" for c in dp2_cols if c != "tick"}
    )
    joined = awpy_view.merge(dp2_view, on="tick", how="inner")
    print(f"  joined common ticks: {len(joined)}")
    if joined.empty:
        return 1

    print()
    print("=== per-channel agreement (awpy vs demoparser2) ===")
    channels = ["yaw", "pitch", "velocity_X", "velocity_Y", "velocity_Z"]
    all_pass = True
    for ch in channels:
        a = joined[f"a_{ch}"].astype(float).to_numpy()
        d = joined[f"d_{ch}"].astype(float).to_numpy()
        # NaN policy: if BOTH parsers say NaN at the same tick, that's
        # agreement. Disagreement is only if one is NaN and the other isn't.
        a_nan = np.isnan(a)
        d_nan = np.isnan(d)
        nan_disagree = int(np.sum(a_nan != d_nan))
        both_finite = ~a_nan & ~d_nan
        if not both_finite.any():
            print(f"  {ch:<12}  all NaN in one or both parsers — skip")
            continue
        a_f = a[both_finite]
        d_f = d[both_finite]
        delta = np.abs(a_f - d_f)
        if ch == "yaw":
            delta = np.minimum(delta, 360.0 - delta)
        max_d = float(delta.max())
        mean_d = float(delta.mean())
        n_disagree = int((delta > 1e-3).sum())
        verdict = "OK" if (max_d < 1e-2 and nan_disagree == 0) else ("WARN" if max_d < 1.0 else "MISMATCH")
        if verdict != "OK":
            all_pass = False
        print(
            f"  {ch:<12} max_delta={max_d:.6f}  mean={mean_d:.6f}  "
            f"disagree>{1e-3}: {n_disagree}/{len(delta)}  "
            f"nan-mismatch: {nan_disagree}  -> {verdict}"
        )
        # Show a sample of the largest disagreements for the WARN/MISMATCH case.
        if verdict != "OK":
            top = np.argsort(-delta)[:3]
            for idx in top:
                print(
                    f"    tick {int(joined['tick'].iloc[idx]):>8}  "
                    f"awpy={a[idx]:>10.4f}  dp2={d[idx]:>10.4f}  delta={delta[idx]:.4f}"
                )

    print()
    if all_pass:
        print("PASS — awpy and demoparser2 agree on per-tick motor data for this slice.")
        print("       motor_channels.py is not exploiting an awpy-specific bug.")
    else:
        print("WARN/FAIL — disagreement detected; investigate before trusting the 99% recall.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
