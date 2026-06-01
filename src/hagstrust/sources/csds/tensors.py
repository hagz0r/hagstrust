"""Convert CSDS channels into our motor v1 / rich v2 tensor format.

The CSDS player_vector channel already exposes phi_vel / theta_vel and
speed_2d - the per-tick deltas we used to compute ourselves in
motor_channels.py. We can take them directly and skip the diff(). Where
column names diverge from our reference implementation we fall back to
the same _resolve_col convention.

Output shape per round: (NUM_CHANNELS, FIXED_LENGTH) float32, pad/truncate
identical to extract_round_motor_tensors. is_alive is derived from
player_status.health when present, else from player_vector presence
(no player_status row at that tick == probably dead).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from hagstrust.ml.motor_channels import (
    DEFAULT_DEMO_TICKRATE,
    DEFAULT_FIXED_LENGTH,
    DEFAULT_TARGET_HZ,
    MIN_RAW_STEPS,
    _resolve_col,
)
from hagstrust.sources.csds.reader import MatchChannels

# CSDS normalisation: same constants as rich_channels.py so the resulting
# v2 tensors are directly comparable with our own-extracted ones.
_POS_SCALE = 1024.0
_HP_SCALE = 100.0
_ARMOR_SCALE = 100.0
_YAW_SCALE = 360.0
_PITCH_SCALE = 90.0


def _safe(df: pd.DataFrame, col: str | None, n: int) -> np.ndarray:
    if col is None or col not in df.columns:
        return np.zeros(n, dtype=np.float32)
    arr = df[col].astype(np.float32).to_numpy()
    return np.nan_to_num(arr, nan=0.0)


def _tickrate_from_header(header: pd.DataFrame) -> int:
    """Best-effort tickrate extraction from CSDS header. Default to 64."""
    if header.empty:
        return DEFAULT_DEMO_TICKRATE
    for col in ("tick_rate", "tickRate"):
        if col in header.columns:
            v = header[col].iloc[0]
            try:
                rate = int(v)
                if rate > 0:
                    return rate
            except (TypeError, ValueError):
                continue
    return DEFAULT_DEMO_TICKRATE


def _build_steamid_map(personal: pd.DataFrame) -> dict[int, str]:
    """Map player_id_fixed -> steam_id from player_personal."""
    if personal.empty or "steam_id" not in personal.columns:
        return {}
    key = "player_id_fixed" if "player_id_fixed" in personal.columns else "player_id"
    if key not in personal.columns:
        return {}
    out: dict[int, str] = {}
    for _, row in personal[[key, "steam_id"]].dropna().iterrows():
        try:
            pid = int(row[key])
            sid = str(row["steam_id"]).strip()
            if sid and sid != "0" and sid != "nan":
                out[pid] = sid
        except (TypeError, ValueError):
            continue
    return out


def _build_firing_mask(
    weapon_fire: pd.DataFrame,
    player_key_col: str,
) -> dict[tuple[int, int], np.ndarray]:
    """Build {(player_id, round_num) -> array-of-ticks} for weapon_fire events."""
    out: dict[tuple[int, int], np.ndarray] = {}
    if weapon_fire.empty:
        return out
    if "tick" not in weapon_fire.columns:
        return out
    if player_key_col not in weapon_fire.columns:
        # Fall back to a less-specific key
        for cand in ("player_id_fixed", "player_id"):
            if cand in weapon_fire.columns:
                player_key_col = cand
                break
        else:
            return out
    if "round" not in weapon_fire.columns and "round_num" not in weapon_fire.columns:
        return out
    rc = "round" if "round" in weapon_fire.columns else "round_num"
    sub = weapon_fire[[player_key_col, rc, "tick"]].dropna()
    for (pid, rn), grp in sub.groupby([player_key_col, rc], dropna=True):
        try:
            key = (int(pid), int(rn))
        except (TypeError, ValueError):
            continue
        out[key] = grp["tick"].astype(np.int64).to_numpy()
    return out


def _join_status_to_vector(
    pv: pd.DataFrame,
    status: pd.DataFrame,
    player_key: str,
) -> pd.DataFrame:
    """Add health/armor columns to player_vector via merge_asof on tick.

    player_status is typically also per-tick but may be at a different rate.
    Asof-merge picks the most recent status row <= the vector tick.
    """
    if status.empty:
        out = pv.copy()
        out["health"] = np.nan
        out["armor"] = np.nan
        return out

    rc = "round" if "round" in pv.columns else "round_num"
    if rc not in status.columns:
        status = status.copy()
        status[rc] = 0

    h_col = _resolve_col(status, ["health", "hp"])
    a_col = _resolve_col(status, ["armor_value", "armor"])
    if h_col is None and a_col is None:
        out = pv.copy()
        out["health"] = np.nan
        out["armor"] = np.nan
        return out

    keep_cols = [player_key, rc, "tick"] + [c for c in (h_col, a_col) if c]
    if any(c not in status.columns for c in keep_cols):
        out = pv.copy()
        out["health"] = np.nan
        out["armor"] = np.nan
        return out

    status_sub = status[keep_cols].sort_values([player_key, rc, "tick"])
    pv_sorted = pv.sort_values([player_key, rc, "tick"])
    merged = pd.merge_asof(
        pv_sorted,
        status_sub,
        by=[player_key, rc],
        on="tick",
        direction="backward",
        suffixes=("", "_status"),
    )
    # Normalise output column names.
    if h_col and h_col != "health":
        merged["health"] = merged[h_col]
    if a_col and a_col != "armor":
        merged["armor"] = merged[a_col]
    if "health" not in merged.columns:
        merged["health"] = np.nan
    if "armor" not in merged.columns:
        merged["armor"] = np.nan
    return merged


def _extract_round_tensors(
    mc: MatchChannels,
    *,
    rich: bool,
    target_hz: int,
    fixed_length: int,
) -> list[dict]:
    pv = mc.player_vector
    if pv.empty:
        return []

    # Identify the canonical per-player key.
    player_key = "player_id_fixed" if "player_id_fixed" in pv.columns else "player_id"
    if player_key not in pv.columns or "tick" not in pv.columns:
        return []

    rc = "round" if "round" in pv.columns else "round_num"
    if rc not in pv.columns:
        return []

    steamid_map = _build_steamid_map(mc.player_personal)
    if not steamid_map:
        # No identity ground truth - skip this match
        return []

    tickrate = _tickrate_from_header(mc.header)
    stride = max(1, int(round(tickrate / target_hz)))

    firing_lookup = _build_firing_mask(mc.weapon_fire, player_key)

    if rich:
        pv = _join_status_to_vector(pv, mc.player_status, player_key)

    out: list[dict] = []
    for (pid_raw, round_raw), group in pv.groupby([player_key, rc]):
        try:
            pid = int(pid_raw)
            round_num = int(round_raw)
        except (TypeError, ValueError):
            continue
        steamid = steamid_map.get(pid)
        if not steamid:
            continue

        sub = group.sort_values("tick").iloc[::stride].reset_index(drop=True)
        n = len(sub)
        if n < MIN_RAW_STEPS:
            continue

        # Motor v1 channels — phi_vel/theta_vel/speed_2d are already in CSDS.
        phi_vel = _safe(sub, _resolve_col(sub, ["phi_vel"]), n)
        theta_vel = _safe(sub, _resolve_col(sub, ["theta_vel"]), n)
        # d2 = first diff of the velocity (since velocity = first diff of angle)
        d2_yaw = np.diff(phi_vel, prepend=phi_vel[0] if n > 0 else 0)
        d2_pitch = np.diff(theta_vel, prepend=theta_vel[0] if n > 0 else 0)
        speed = _safe(sub, _resolve_col(sub, ["speed_2d", "speed"]), n)
        # Fall back: derive speed from x_vel/y_vel if speed_2d missing
        if not (speed > 0).any() and ("x_vel" in sub.columns and "y_vel" in sub.columns):
            vx = _safe(sub, "x_vel", n)
            vy = _safe(sub, "y_vel", n)
            speed = np.sqrt(vx * vx + vy * vy).astype(np.float32)
        v_z = _safe(sub, _resolve_col(sub, ["z_vel", "fall_velocity"]), n)

        # Firing mask
        firing = np.zeros(n, dtype=np.float32)
        ticks_arr = sub["tick"].astype(np.int64).to_numpy()
        shot_ticks = firing_lookup.get((pid, round_num))
        if shot_ticks is not None and shot_ticks.size > 0:
            positions = np.searchsorted(ticks_arr, shot_ticks)
            positions = np.clip(positions, 0, n - 1)
            firing[positions] = 1.0

        v1_channels = [
            phi_vel.astype(np.float32),
            theta_vel.astype(np.float32),
            d2_yaw.astype(np.float32),
            d2_pitch.astype(np.float32),
            speed.astype(np.float32),
            v_z.astype(np.float32),
            firing,
        ]

        if not rich:
            channels = np.stack(v1_channels, axis=0)
        else:
            eye_yaw_raw = _safe(sub, _resolve_col(sub, ["phi_ang", "eye_yaw", "yaw"]), n)
            eye_pitch_raw = _safe(sub, _resolve_col(sub, ["theta_ang", "eye_pitch", "pitch"]), n)
            eye_yaw = (eye_yaw_raw % _YAW_SCALE) / _YAW_SCALE
            eye_pitch = np.clip(eye_pitch_raw / _PITCH_SCALE, -1.0, 1.0)
            pos_x = _safe(sub, _resolve_col(sub, ["x_pos", "X"]), n) / _POS_SCALE
            pos_y = _safe(sub, _resolve_col(sub, ["y_pos", "Y"]), n) / _POS_SCALE
            pos_z = _safe(sub, _resolve_col(sub, ["z_pos", "Z"]), n) / _POS_SCALE
            health = _safe(sub, "health", n) / _HP_SCALE
            armor = _safe(sub, "armor", n) / _ARMOR_SCALE
            is_alive = (health > 0).astype(np.float32) if (health > 0).any() else np.ones(n, dtype=np.float32)

            channels = np.stack(
                v1_channels
                + [
                    eye_yaw.astype(np.float32),
                    eye_pitch.astype(np.float32),
                    pos_x.astype(np.float32),
                    pos_y.astype(np.float32),
                    pos_z.astype(np.float32),
                    health.astype(np.float32),
                    armor.astype(np.float32),
                    is_alive,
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


def build_v1_tensors(
    mc: MatchChannels,
    *,
    target_hz: int = DEFAULT_TARGET_HZ,
    fixed_length: int = DEFAULT_FIXED_LENGTH,
) -> list[dict]:
    """7-channel motor v1 tensors for every (player, round) in this match."""
    return _extract_round_tensors(
        mc, rich=False, target_hz=target_hz, fixed_length=fixed_length
    )


def build_v2_tensors(
    mc: MatchChannels,
    *,
    target_hz: int = DEFAULT_TARGET_HZ,
    fixed_length: int = DEFAULT_FIXED_LENGTH,
) -> list[dict]:
    """15-channel rich v2 tensors for every (player, round) in this match."""
    return _extract_round_tensors(
        mc, rich=True, target_hz=target_hz, fixed_length=fixed_length
    )
