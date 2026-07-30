"""Extract per-(player, round) RICH tensors from a parsed CS2 demo.

Superset of the v1 motor schema. Adds 8 contextual channels (eye angles,
absolute position, health, armor, alive-state) so future model experiments
can pull positional/state features WITHOUT re-downloading and re-parsing
the source demo.

Per-timestep channels (downsampled from 64-tick to ~16 Hz by default):
  0:  d_yaw      — wrapped yaw delta (mouse horizontal angular velocity)
  1:  d_pitch    — pitch delta (vertical angular velocity)
  2:  d2_yaw     — yaw second difference (angular acceleration)
  3:  d2_pitch   — pitch second difference
  4:  speed      — horizontal velocity magnitude sqrt(vx^2 + vy^2)
  5:  v_z        — vertical velocity (jump/fall)
  6:  firing     — 1.0 on downsampled steps adjacent to a weapon_fire event
  --- v1 boundary ---
  7:  eye_yaw    — absolute yaw in [0, 360); raw / 360 for [0, 1) range
  8:  eye_pitch  — absolute pitch / 90 for roughly [-1, 1] range
  9:  pos_x      — world X / 1024 (map units, approx +/- 4 typical)
  10: pos_y      — world Y / 1024
  11: pos_z      — world Z / 1024
  12: health     — health / 100 (in [0, 1])
  13: armor      — armor / 100 (in [0, 1])
  14: is_alive   — 1.0 while alive, 0.0 after death (in this round)

Coexists with v1: motor_channels.py stays the canonical model input until a
v2 model is trained. Bumping RICH_SCHEMA_VERSION rotates the cache dir.
"""

from __future__ import annotations

import numpy as np

from hagstrust.ml.motor_channels import (
    DEFAULT_DEMO_TICKRATE,
    DEFAULT_FIXED_LENGTH,
    DEFAULT_TARGET_HZ,
    MIN_RAW_STEPS,
    _assign_round_num,
    _resolve_col,
)

# Bump whenever RICH_CHANNEL_NAMES / NUM_RICH_CHANNELS / sample rate / fixed
# length / normalisation constants change so stale tensors are re-extracted.
RICH_SCHEMA_VERSION = "v2"

RICH_CHANNEL_NAMES = (
    "d_yaw",
    "d_pitch",
    "d2_yaw",
    "d2_pitch",
    "speed",
    "v_z",
    "firing",
    "eye_yaw",
    "eye_pitch",
    "pos_x",
    "pos_y",
    "pos_z",
    "health",
    "armor",
    "is_alive",
)
NUM_RICH_CHANNELS = len(RICH_CHANNEL_NAMES)

# Channel index slices for callers that want to drop the rich-only tail
# and reuse v1-shaped tensors (e.g. running the current v1 model against
# v2-extracted data).
MOTOR_CHANNEL_SLICE = slice(0, 7)
CONTEXT_CHANNEL_SLICE = slice(7, 15)

# Normalisation constants. Picked so each channel lands in roughly [-1, 1]
# without per-match scaling (so different matches stay comparable).
_POS_SCALE = 1024.0  # CS2 map coords typically span +/- 4000 units
_HP_SCALE = 100.0
_ARMOR_SCALE = 100.0
_YAW_SCALE = 360.0
_PITCH_SCALE = 90.0


def _safe_float(df, col: str | None, n: int) -> np.ndarray:
    """Pull a float32 column from df, NaN -> 0, with a zero fallback if missing."""
    if col is None or col not in df.columns:
        return np.zeros(n, dtype=np.float32)
    arr = df[col].astype(np.float32).to_numpy()
    return np.nan_to_num(arr, nan=0.0)


def extract_round_rich_tensors(
    parsed,
    *,
    target_hz: int = DEFAULT_TARGET_HZ,
    fixed_length: int = DEFAULT_FIXED_LENGTH,
) -> list[dict]:
    """Build rich tensors for every (player, round) in this demo.

    Returns list of {steamid, round_num, tensor: ndarray(15, L), raw_length}.
    Empty list if the parse lacks the columns needed for the motor backbone.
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
    x_col = _resolve_col(ticks, ["X", "x", "pos_x", "position_X"])
    y_col = _resolve_col(ticks, ["Y", "y", "pos_y", "position_Y"])
    z_col = _resolve_col(ticks, ["Z", "z", "pos_z", "position_Z"])
    health_col = _resolve_col(ticks, ["health", "hp"])
    armor_col = _resolve_col(ticks, ["armor_value", "armor"])
    alive_col = _resolve_col(ticks, ["is_alive", "alive"])

    if steamid_col is None or yaw_col is None or pitch_col is None or "tick" not in ticks.columns:
        return []

    # Pre-build per-(player, round) shot-tick lookup, same as v1.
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
        n = len(sub)
        if n < MIN_RAW_STEPS:
            continue

        yaw = _safe_float(sub, yaw_col, n)
        pitch = _safe_float(sub, pitch_col, n)
        vx = _safe_float(sub, vx_col, n)
        vy = _safe_float(sub, vy_col, n)
        vz = _safe_float(sub, vz_col, n)
        ticks_arr = sub["tick"].astype(np.int64).to_numpy()

        # v1 motor channels.
        d_yaw_raw = np.diff(yaw, prepend=yaw[0])
        d_yaw = ((d_yaw_raw + 180.0) % 360.0) - 180.0
        d_pitch = np.diff(pitch, prepend=pitch[0])
        d2_yaw = np.diff(d_yaw, prepend=d_yaw[0])
        d2_pitch = np.diff(d_pitch, prepend=d_pitch[0])
        speed = np.sqrt(vx * vx + vy * vy).astype(np.float32)

        firing = np.zeros(n, dtype=np.float32)
        shot_ticks = shots_lookup.get((steamid, round_num))
        if shot_ticks is not None and shot_ticks.size > 0:
            positions = np.searchsorted(ticks_arr, shot_ticks)
            positions = np.clip(positions, 0, n - 1)
            firing[positions] = 1.0

        # v2 contextual channels — normalised so each lands in ~[-1, 1] without
        # per-match scaling.
        eye_yaw = (yaw % _YAW_SCALE) / _YAW_SCALE  # [0, 1)
        eye_pitch = np.clip(pitch / _PITCH_SCALE, -1.0, 1.0)
        pos_x = _safe_float(sub, x_col, n) / _POS_SCALE
        pos_y = _safe_float(sub, y_col, n) / _POS_SCALE
        pos_z = _safe_float(sub, z_col, n) / _POS_SCALE

        health = _safe_float(sub, health_col, n) / _HP_SCALE
        armor = _safe_float(sub, armor_col, n) / _ARMOR_SCALE

        if alive_col is not None:
            is_alive = np.asarray(sub[alive_col], dtype=np.float32)
            is_alive = np.nan_to_num(is_alive, nan=0.0)
        else:
            # Derive from health > 0 if the parser didn't expose is_alive.
            is_alive = (health > 0.0).astype(np.float32)

        channels = np.stack(
            [
                d_yaw.astype(np.float32),
                d_pitch.astype(np.float32),
                d2_yaw.astype(np.float32),
                d2_pitch.astype(np.float32),
                speed,
                vz.astype(np.float32),
                firing,
                eye_yaw.astype(np.float32),
                eye_pitch.astype(np.float32),
                pos_x.astype(np.float32),
                pos_y.astype(np.float32),
                pos_z.astype(np.float32),
                health.astype(np.float32),
                armor.astype(np.float32),
                is_alive.astype(np.float32),
            ],
            axis=0,
        )

        T = channels.shape[1]
        if T >= fixed_length:
            channels = channels[:, :fixed_length]
            raw_length = fixed_length
        else:
            channels = np.pad(
                channels,
                ((0, 0), (0, fixed_length - T)),
                mode="constant",
                constant_values=0.0,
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
