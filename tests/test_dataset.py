"""Tests for hagstrust.ml.dataset — scan, split, and channel stats."""
from __future__ import annotations

import numpy as np
import pytest

from hagstrust.ml.dataset import (
    TensorStore,
    compute_channel_stats,
    scan_tensor_dir,
    split_by_match,
    split_by_player,
)

# conftest.py provides `synthetic_npz_dir` (session scope)
# N_PLAYERS=4, ROUNDS_PER_PLAYER=5, N_MATCHES=2 → 40 total segments


def test_scan_tensor_dir_flat_list(synthetic_npz_dir):
    """scan_tensor_dir returns a flat segment list matching all npz contents."""
    segments = scan_tensor_dir(synthetic_npz_dir)
    # 2 files * 4 players * 5 rounds = 40 segments
    assert len(segments) == 40
    match_ids = {s.match_id for s in segments}
    assert len(match_ids) == 2
    steamids = {s.steamid for s in segments}
    assert len(steamids) == 4  # 4 fake players
    for seg in segments:
        assert isinstance(seg.round_num, int)
        assert isinstance(seg.seg_idx, int)


def test_split_by_match_deterministic_and_covers(synthetic_npz_dir):
    """split_by_match is deterministic per seed; train+test cover all segments."""
    segments = scan_tensor_dir(synthetic_npz_dir)
    train1, test1 = split_by_match(segments, test_fraction=0.5, seed=7)
    train2, test2 = split_by_match(segments, test_fraction=0.5, seed=7)
    # Determinism: same seed → same splits.
    assert {s.match_id + str(s.seg_idx) for s in train1} == {
        s.match_id + str(s.seg_idx) for s in train2
    }
    # Coverage: union = full set, intersection = empty.
    all_ids = {s.match_id + str(s.seg_idx) for s in segments}
    train_ids = {s.match_id + str(s.seg_idx) for s in train1}
    test_ids = {s.match_id + str(s.seg_idx) for s in test1}
    assert train_ids | test_ids == all_ids
    assert train_ids & test_ids == set()


def test_split_by_match_no_match_overlap(synthetic_npz_dir):
    """split_by_match guarantees no match_id appears in both train and test."""
    segments = scan_tensor_dir(synthetic_npz_dir)
    train, test = split_by_match(segments, test_fraction=0.5, seed=0)
    train_matches = {s.match_id for s in train}
    test_matches = {s.match_id for s in test}
    assert train_matches.isdisjoint(test_matches)


def test_split_by_player_held_out_never_in_train(synthetic_npz_dir):
    """Held-out players in test never appear in the train set."""
    segments = scan_tensor_dir(synthetic_npz_dir)
    # With 4 players each appearing in 2 matches they are all eligible.
    train, test = split_by_player(segments, test_fraction=0.5, seed=0)
    train_players = {s.steamid for s in train}
    test_players = {s.steamid for s in test}
    assert train_players.isdisjoint(test_players), (
        f"Players leaked into both splits: {train_players & test_players}"
    )


def test_compute_channel_stats_shape(synthetic_npz_dir):
    """compute_channel_stats returns (mean, std) each of shape (7,)."""
    segments = scan_tensor_dir(synthetic_npz_dir)
    train, _ = split_by_match(segments, test_fraction=0.5, seed=0)
    store = TensorStore()
    mean, std = compute_channel_stats(train, tensor_root=synthetic_npz_dir, store=store)
    assert mean.shape == (7,), f"mean shape {mean.shape} != (7,)"
    assert std.shape == (7,), f"std shape {std.shape} != (7,)"
    assert np.all(std > 0), "std must be positive (low-variance channels clamped to 1.0)"
