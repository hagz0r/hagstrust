"""Shared pytest fixtures for the ML regression suite.

All fixtures are synthetic — no real data/ml/tensors/*.npz files required.
"""
from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from hagstrust.ml.encoder import MotorEncoder  # noqa: E402

NUM_CHANNELS = 7
FIXED_LENGTH = 1024
N_PLAYERS = 4
ROUNDS_PER_PLAYER = 5  # rounds per player per match
N_MATCHES = 2  # 2 fake matches so split helpers have something to work with


def _make_npz(path, match_id: str, rng: np.random.Generator) -> None:
    """Write a synthetic .npz file mimicking the real tensor corpus format."""
    total = N_PLAYERS * ROUNDS_PER_PLAYER
    tensors = rng.standard_normal((total, NUM_CHANNELS, FIXED_LENGTH)).astype(np.float32)
    steamids = np.array(
        [str(1000 + p) for p in range(N_PLAYERS) for _ in range(ROUNDS_PER_PLAYER)]
    )
    rounds = np.array(
        [r for _ in range(N_PLAYERS) for r in range(ROUNDS_PER_PLAYER)], dtype=np.int32
    )
    match_arr = np.array([match_id])
    np.savez(
        path,
        tensors=tensors,
        steamids=steamids,
        rounds=rounds,
        match=match_arr,
    )


@pytest.fixture(scope="session")
def synthetic_npz_dir(tmp_path_factory):
    """Tmp dir with deterministic seeded .npz tensors (no real corpus needed)."""
    root = tmp_path_factory.mktemp("tensors")
    rng = np.random.default_rng(42)
    for i in range(N_MATCHES):
        match_id = f"fake_match_{i:03d}"
        _make_npz(root / f"{match_id}.npz", match_id, rng)
    return root


@pytest.fixture(scope="session")
def tiny_encoder():
    """A MotorEncoder with embed_dim=32 for fast CPU forward passes."""
    model = MotorEncoder(in_channels=NUM_CHANNELS, embed_dim=32)
    model.eval()
    return model
