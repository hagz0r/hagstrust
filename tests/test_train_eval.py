"""Tests for hagstrust.ml.train — evaluate_recall and motor_cosine_baseline."""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pytest

torch = pytest.importorskip("torch")
from torch.utils.data import DataLoader

from hagstrust.ml.dataset import (
    MotorSegmentDataset,
    TensorStore,
    build_label_map,
    compute_channel_stats,
    scan_tensor_dir,
    split_by_match,
)
from hagstrust.ml.train import evaluate_recall, motor_cosine_baseline


# conftest provides `synthetic_npz_dir` and `tiny_encoder`


def _make_loader(segments, tensor_root, mean, std, store):
    """Build a DataLoader that yields (tensor, label, steamid, match_id)."""
    label_map = build_label_map(segments)
    ds = MotorSegmentDataset(
        segments,
        tensor_root=tensor_root,
        label_to_id=label_map,
        mean=mean,
        std=std,
        store=store,
    )

    def _collate(batch):
        tensors = torch.stack([b[0] for b in batch])
        labels = torch.tensor([b[1] for b in batch], dtype=torch.long)
        return tensors, labels, [b[2] for b in batch], [b[3] for b in batch]

    return DataLoader(ds, batch_size=len(segments), shuffle=False, collate_fn=_collate)


def test_evaluate_recall_keys_and_n_queries(synthetic_npz_dir, tiny_encoder):
    """evaluate_recall returns expected @K keys and positive n_queries.

    We use ks=(1, 3, 5) — the synthetic pool has 4 players x 2 matches = 8
    pooled entries; max_k must be < pool_size so we cap at 5.
    """
    segments = scan_tensor_dir(synthetic_npz_dir)
    store = TensorStore()
    mean, std = compute_channel_stats(segments, tensor_root=synthetic_npz_dir, store=store)
    loader = _make_loader(segments, synthetic_npz_dir, mean, std, store)

    result = evaluate_recall(tiny_encoder, loader, device="cpu", ks=(1, 3, 5))

    for k in (1, 3, 5):
        assert f"@{k}" in result, f"Missing @{k} key in result"
        assert 0.0 <= result[f"@{k}"] <= 1.0, f"recall@{k} out of [0,1] range"
    assert result["n_queries"] > 0, "n_queries should be > 0 for multi-match players"


def test_evaluate_recall_high_for_perfect_embeddings(synthetic_npz_dir, tiny_encoder):
    """recall@1 near 1.0 when same-player embeddings are manually clustered.

    We override the encoder's forward pass to return deterministic embeddings
    where players are clearly separated — then recall@1 should be 1.0.
    """
    import torch.nn.functional as F

    segments = scan_tensor_dir(synthetic_npz_dir)
    store = TensorStore()
    mean, std = compute_channel_stats(segments, tensor_root=synthetic_npz_dir, store=store)
    label_map = build_label_map(segments)

    # Build per-segment "perfect" embeddings: same steamid → same direction.
    rng = np.random.default_rng(1)
    player_vecs = {
        sid: rng.standard_normal(32).astype(np.float32) for sid in label_map
    }
    # Normalise.
    for sid in player_vecs:
        v = player_vecs[sid]
        player_vecs[sid] = v / (np.linalg.norm(v) + 1e-12)

    # Build fake dataset that returns pre-computed embeddings.
    ds = MotorSegmentDataset(
        segments,
        tensor_root=synthetic_npz_dir,
        label_to_id=label_map,
        mean=mean,
        std=std,
        store=store,
    )

    # Patch the model: return the player's deterministic embedding regardless of input.
    import torch

    class _PerfectEncoder:
        """Fake encoder that returns perfect player-specific embeddings."""

        def __call__(self, x: torch.Tensor) -> torch.Tensor:
            return x  # will be replaced below

        def eval(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    steamid_order = [ds[i][2] for i in range(len(ds))]

    class _FixedLoader:
        """Fake DataLoader that yields tensors, labels, steamids, match_ids."""

        def __iter__(self):
            tensors_list = []
            labels_list = []
            sids = []
            mids = []
            for i, seg in enumerate(segments):
                v = torch.from_numpy(player_vecs[seg.steamid])
                tensors_list.append(v)
                labels_list.append(label_map[seg.steamid])
                sids.append(seg.steamid)
                mids.append(seg.match_id)
            yield (
                torch.stack(tensors_list),
                torch.tensor(labels_list),
                sids,
                mids,
            )

    class _FakeEncoder(torch.nn.Module):
        def forward(self, x):
            # x already contains pre-computed embeddings; just L2-norm.
            return F.normalize(x, p=2, dim=1)

        def eval(self):
            return self

    fake_model = _FakeEncoder()
    result = evaluate_recall(fake_model, _FixedLoader(), device="cpu", ks=(1, 3, 5))

    # With perfect same-player embeddings and >=2 matches per player, recall@1==1.0.
    assert result["@1"] == pytest.approx(1.0), (
        f"Expected recall@1=1.0 with perfect embeddings, got {result['@1']}"
    )


def test_motor_cosine_baseline_recall_keys(synthetic_npz_dir):
    """motor_cosine_baseline returns @1/@3/@5 keys with n_queries > 0.

    Synthetic pool: 4 players x 2 matches = 8 pooled entries; we cap ks at 5
    so max_k < pool_size (required by np.argpartition).
    """
    segments = scan_tensor_dir(synthetic_npz_dir)
    result = motor_cosine_baseline(segments, tensor_root=synthetic_npz_dir, ks=(1, 3, 5))
    for k in (1, 3, 5):
        assert f"@{k}" in result
        assert 0.0 <= result[f"@{k}"] <= 1.0
    assert result["n_queries"] > 0


def test_motor_cosine_baseline_with_and_without_train(synthetic_npz_dir):
    """motor_cosine_baseline with and without train_segments returns same key shape.

    We use ks=(1, 3) so max_k stays well below the test pool size (4 entries).
    """
    segments = scan_tensor_dir(synthetic_npz_dir)
    train, test = split_by_match(segments, test_fraction=0.5, seed=0)

    result_no_train = motor_cosine_baseline(test, tensor_root=synthetic_npz_dir, ks=(1, 3))
    result_with_train = motor_cosine_baseline(
        test, tensor_root=synthetic_npz_dir, train_segments=train, ks=(1, 3)
    )

    assert set(result_no_train.keys()) == set(result_with_train.keys())
    assert result_with_train["n_queries"] == result_no_train["n_queries"]
