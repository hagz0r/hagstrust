"""Tests for hagstrust.ml.motor_channels — the 7-channel tensor extractor."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from hagstrust.ml.motor_channels import (
    DEFAULT_FIXED_LENGTH,
    MIN_RAW_STEPS,
    NUM_CHANNELS,
    extract_round_motor_tensors,
)


# ---------------------------------------------------------------------------
# Helper — builds a minimal parsed object with the expected DataFrame shape
# ---------------------------------------------------------------------------

def _make_parsed(
    n_ticks: int = 64,
    yaw_range: tuple[float, float] = (0.0, 360.0),
    include_shots: bool = False,
    steamid: str = "76561198000000001",
    round_num: int = 1,
) -> SimpleNamespace:
    """Create a minimal parsed demo namespace for testing."""
    rng = np.random.default_rng(0)
    yaws = np.linspace(yaw_range[0], yaw_range[1], n_ticks, dtype=np.float32)
    pitches = (rng.uniform(-89.0, 89.0, n_ticks)).astype(np.float32)
    vx = rng.uniform(-300, 300, n_ticks).astype(np.float32)
    vy = rng.uniform(-300, 300, n_ticks).astype(np.float32)
    vz = np.zeros(n_ticks, dtype=np.float32)

    ticks = pd.DataFrame(
        {
            "tick": np.arange(n_ticks, dtype=np.int64),
            "steamid": steamid,
            "round_num": round_num,
            "yaw": yaws,
            "pitch": pitches,
            "velocity_X": vx,
            "velocity_Y": vy,
            "velocity_Z": vz,
        }
    )

    shots = pd.DataFrame()
    if include_shots:
        shots = pd.DataFrame(
            {
                "tick": np.array([10, 20, 30], dtype=np.int64),
                "player_steamid": steamid,
                "round_num": round_num,
            }
        )

    rounds = pd.DataFrame()
    header = {"tick_rate": 64}

    return SimpleNamespace(ticks=ticks, shots=shots, rounds=rounds, header=header)


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------


def test_tensor_shape_standard():
    """Round tensor shape is (NUM_CHANNELS, FIXED_LENGTH) for a normal round."""
    parsed = _make_parsed(n_ticks=1024)
    results = extract_round_motor_tensors(parsed)
    assert len(results) == 1
    t = results[0]["tensor"]
    assert t.shape == (NUM_CHANNELS, DEFAULT_FIXED_LENGTH)
    assert t.dtype == np.float32


def test_yaw_delta_wrapped_range():
    """Channels 0-3 (d_yaw, d_pitch, d2_yaw, d2_pitch) should have plausible
    ranges; specifically d_yaw must lie in (-180, 180] due to wrap-around."""
    parsed = _make_parsed(n_ticks=1024)
    results = extract_round_motor_tensors(parsed)
    t = results[0]["tensor"]
    d_yaw = t[0]  # channel 0
    # Wrapped yaw deltas must lie strictly within (-180, 180].
    assert np.all(d_yaw >= -180.0), f"d_yaw min {d_yaw.min()} < -180"
    assert np.all(d_yaw <= 180.0), f"d_yaw max {d_yaw.max()} > 180"


def test_short_round_zero_padded():
    """A round shorter than FIXED_LENGTH is zero-padded to shape (C, FIXED_LENGTH)."""
    n_ticks = 200  # shorter than 1024
    parsed = _make_parsed(n_ticks=n_ticks)
    results = extract_round_motor_tensors(parsed)
    assert len(results) == 1
    t = results[0]["tensor"]
    assert t.shape == (NUM_CHANNELS, DEFAULT_FIXED_LENGTH)
    # After raw_length columns the tensor must be zero.
    raw_len = results[0]["raw_length"]
    assert raw_len < DEFAULT_FIXED_LENGTH
    assert np.all(t[:, raw_len:] == 0.0), "Padding region should be all zeros"


def test_long_round_truncated():
    """A round longer than FIXED_LENGTH is truncated to (C, FIXED_LENGTH)."""
    n_ticks = 3000  # longer than 1024 at 64-tick / stride=4 → ~750 after ds
    # We need raw ticks before downsampling to exceed FIXED_LENGTH.
    # stride = max(1, round(64/16)) = 4; so we need > 1024*4 raw ticks.
    n_ticks = 5000
    parsed = _make_parsed(n_ticks=n_ticks)
    results = extract_round_motor_tensors(parsed)
    assert len(results) == 1
    t = results[0]["tensor"]
    assert t.shape == (NUM_CHANNELS, DEFAULT_FIXED_LENGTH)
    assert results[0]["raw_length"] == DEFAULT_FIXED_LENGTH


def test_min_raw_steps_filter():
    """Rounds with fewer than MIN_RAW_STEPS ticks after downsampling are dropped."""
    # stride=4 at 64hz→16hz; MIN_RAW_STEPS=16 means we need >=16 sampled ticks
    # Use n_ticks=10 (after stride=4: 2 or 3 samples) — should be filtered.
    parsed = _make_parsed(n_ticks=10)
    results = extract_round_motor_tensors(parsed)
    assert results == [], f"Expected empty but got {len(results)} results"


def test_firing_channel_binary():
    """Channel 6 (firing) should contain only 0.0 and 1.0 values."""
    parsed = _make_parsed(n_ticks=1024, include_shots=True)
    results = extract_round_motor_tensors(parsed)
    assert len(results) == 1
    firing = results[0]["tensor"][6]
    unique = np.unique(firing)
    assert set(unique).issubset({0.0, 1.0}), f"Non-binary values in firing: {unique}"


def test_missing_required_cols_returns_empty():
    """extract_round_motor_tensors returns [] when ticks lacks steamid/yaw."""
    parsed = _make_parsed(n_ticks=100)
    # Remove the yaw column — extractor should bail out gracefully.
    parsed.ticks = parsed.ticks.drop(columns=["yaw"])
    results = extract_round_motor_tensors(parsed)
    assert results == [], "Expected empty list when required columns missing"
