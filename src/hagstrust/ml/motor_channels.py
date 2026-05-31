"""Extract per-(player, round) motor tensors from a parsed CS2 demo.

Motor-only channels — everything here is game-invariant (mouse/view
kinematics + movement kinematics + firing rhythm). Explicitly excluded:
absolute positions (map-specific), weapon class, side, kills.

Per-timestep channels (downsampled from 64-tick → ~16 Hz by default):
  0: d_yaw      — wrapped yaw delta (mouse horizontal angular velocity)
  1: d_pitch    — pitch delta (vertical angular velocity)
  2: d2_yaw     — yaw second difference (angular acceleration)
  3: d2_pitch   — pitch second difference
  4: speed      — horizontal velocity magnitude sqrt(vx²+vy²)
  5: v_z        — vertical velocity (jump/fall)
  6: firing     — 1.0 on downsampled steps adjacent to a weapon_fire event

Output per round: float32 tensor of shape (NUM_CHANNELS, FIXED_LENGTH),
pad/truncated. Segments shorter than MIN_RAW_STEPS are skipped.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Bump this string whenever CHANNEL_NAMES, NUM_CHANNELS, DEFAULT_TARGET_HZ,
# DEFAULT_FIXED_LENGTH, or MIN_RAW_STEPS change so that stale tensors are
# ignored and re-extracted under the new subdirectory.
TENSOR_SCHEMA_VERSION = "v1"

DEFAULT_TARGET_HZ = 16
# 1024 timesteps at 16 Hz = 64 s, which covers a typical CS round including
# bomb plant + defuse (most action happens 30-90 s in). 512 (~32 s) cut off
# 89% of shots in the smoke test because they cluster post-buy-time.
DEFAULT_FIXED_LENGTH = 1024
DEFAULT_DEMO_TICKRATE = 64
MIN_RAW_STEPS = 16  # drop very short segments (warmup remnants, instant deaths)

CHANNEL_NAMES = ("d_yaw", "d_pitch", "d2_yaw", "d2_pitch", "speed", "v_z", "firing")
NUM_CHANNELS = len(CHANNEL_NAMES)


def _resolve_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    for c in candidates:
        if c in df.columns:
            return c
    return None


def _assign_round_num(ticks_df: pd.DataFrame, rounds_df: pd.DataFrame) -> pd.DataFrame:
    """Assign round_num to each tick by binary-searching against round boundaries."""
    if "round_num" not in rounds_df.columns:
        return ticks_df
    start_col = _resolve_col(
        rounds_df, ["start", "round_start", "freeze_end", "tick_start", "start_tick"]
    )
    end_col = _resolve_col(
        rounds_df, ["end", "round_end", "tick_end", "official_end", "end_tick"]
    )
    if start_col is None or end_col is None:
        return ticks_df
    starts = rounds_df[start_col].astype(np.int64).to_numpy()
    ends = rounds_df[end_col].astype(np.int64).to_numpy()
    nums = rounds_df["round_num"].astype(np.int64).to_numpy()
    sort_idx = np.argsort(starts)
    sorted_starts = starts[sort_idx]
    sorted_ends = ends[sort_idx]
    sorted_nums = nums[sort_idx]
    tick_arr = ticks_df["tick"].astype(np.int64).to_numpy()
    pos = np.searchsorted(sorted_starts, tick_arr, side="right") - 1
    pos = np.clip(pos, 0, len(sorted_starts) - 1)
    assigned = sorted_nums[pos].astype(np.int64)
    # Mark ticks outside any round's [start, end] as -1.
    in_round = (tick_arr >= sorted_starts[pos]) & (tick_arr <= sorted_ends[pos])
    assigned[~in_round] = -1
    out = ticks_df.copy()
    out["round_num"] = assigned
    return out


def extract_round_motor_tensors(
    parsed,
    *,
    target_hz: int = DEFAULT_TARGET_HZ,
    fixed_length: int = DEFAULT_FIXED_LENGTH,
) -> list[dict]:
    """Build motor tensors for every (player, round) in this demo.

    Returns list of {steamid: str, round_num: int, tensor: ndarray(C, L),
    raw_length: int}. Empty list if the parse lacks the columns we need.
    """
    ticks = parsed.ticks
    shots = parsed.shots
    rounds = parsed.rounds

    if ticks.empty:
        return []

    tickrate = int(
        parsed.header.get("tick_rate")
        or parsed.header.get("tickRate")
        or DEFAULT_DEMO_TICKRATE
    )
    stride = max(1, int(round(tickrate / target_hz)))

    # Ensure round_num is on tick rows (awpy v2 sometimes only emits it on events).
    if "round_num" not in ticks.columns and not rounds.empty:
        ticks = _assign_round_num(ticks, rounds)
    if "round_num" not in ticks.columns:
        return []

    steamid_col = _resolve_col(ticks, ["steamid", "player_steamid"])
    yaw_col = _resolve_col(ticks, ["yaw", "eye_yaw", "view_yaw"])
    pitch_col = _resolve_col(ticks, ["pitch", "eye_pitch", "view_pitch"])
    vx_col = _resolve_col(ticks, ["velocity_X", "velocity_x"])
    vy_col = _resolve_col(ticks, ["velocity_Y", "velocity_y"])
    vz_col = _resolve_col(ticks, ["velocity_Z", "velocity_z"])
    if steamid_col is None or yaw_col is None or pitch_col is None or "tick" not in ticks.columns:
        return []

    # Pre-build per-(player, round) shot-tick lookup.
    shots_lookup: dict[tuple[str, int], np.ndarray] = {}
    if not shots.empty:
        shot_sid = _resolve_col(
            shots, ["player_steamid", "steamid", "shooter_steamid", "user_steamid"]
        )
        shot_round = "round_num" if "round_num" in shots.columns else None
        if shot_sid and shot_round and "tick" in shots.columns:
            sub = shots[[shot_sid, shot_round, "tick"]].dropna()
            for (sid, rn), grp in sub.groupby([shot_sid, shot_round], dropna=True):
                try:
                    key = (str(int(sid)), int(rn))
                except (TypeError, ValueError):
                    continue
                shots_lookup[key] = grp["tick"].astype(np.int64).to_numpy()

    # Drop ticks that fell outside any round (warmup / between-round gaps).
    ticks = ticks[(ticks["round_num"] >= 0) & ticks[steamid_col].notna()]
    if ticks.empty:
        return []

    out: list[dict] = []
    for (steamid_raw, round_num), group in ticks.groupby([steamid_col, "round_num"]):
        try:
            steamid = str(int(steamid_raw))
            round_num = int(round_num)
        except (TypeError, ValueError):
            continue

        sub = group.sort_values("tick")
        sub = sub.iloc[::stride].reset_index(drop=True)
        if len(sub) < MIN_RAW_STEPS:
            continue

        yaw = np.nan_to_num(sub[yaw_col].astype(np.float32).to_numpy(), nan=0.0)
        pitch = np.nan_to_num(sub[pitch_col].astype(np.float32).to_numpy(), nan=0.0)
        vx = np.nan_to_num(
            sub[vx_col].astype(np.float32).to_numpy()
            if vx_col else np.zeros(len(sub), dtype=np.float32),
            nan=0.0,
        )
        vy = np.nan_to_num(
            sub[vy_col].astype(np.float32).to_numpy()
            if vy_col else np.zeros(len(sub), dtype=np.float32),
            nan=0.0,
        )
        vz = np.nan_to_num(
            sub[vz_col].astype(np.float32).to_numpy()
            if vz_col else np.zeros(len(sub), dtype=np.float32),
            nan=0.0,
        )
        ticks_arr = sub["tick"].astype(np.int64).to_numpy()

        # Wrapped yaw delta — handles the 360°/0° boundary correctly so a
        # flick from 350° to 10° reads as +20°, not -340°.
        d_yaw_raw = np.diff(yaw, prepend=yaw[0])
        d_yaw = ((d_yaw_raw + 180.0) % 360.0) - 180.0
        d_pitch = np.diff(pitch, prepend=pitch[0])

        d2_yaw = np.diff(d_yaw, prepend=d_yaw[0])
        d2_pitch = np.diff(d_pitch, prepend=d_pitch[0])

        speed = np.sqrt(vx * vx + vy * vy).astype(np.float32)

        firing = np.zeros(len(sub), dtype=np.float32)
        shot_ticks = shots_lookup.get((steamid, round_num))
        if shot_ticks is not None and shot_ticks.size > 0:
            positions = np.searchsorted(ticks_arr, shot_ticks)
            positions = np.clip(positions, 0, len(ticks_arr) - 1)
            firing[positions] = 1.0

        channels = np.stack(
            [
                d_yaw.astype(np.float32),
                d_pitch.astype(np.float32),
                d2_yaw.astype(np.float32),
                d2_pitch.astype(np.float32),
                speed,
                vz.astype(np.float32),
                firing,
            ],
            axis=0,
        )

        T = channels.shape[1]
        if T >= fixed_length:
            channels = channels[:, :fixed_length]
            raw_length = fixed_length
        else:
            channels = np.pad(
                channels, ((0, 0), (0, fixed_length - T)), mode="constant", constant_values=0.0
            )
            raw_length = T

        out.append(
            {
                "steamid": steamid,
                "round_num": round_num,
                "tensor": channels.astype(np.float32),
                "raw_length": raw_length,
            }
        )

    return out
