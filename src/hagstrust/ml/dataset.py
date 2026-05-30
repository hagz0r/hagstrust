"""PyTorch Dataset over motor-tensor .npz files + train/test split helpers.

The extraction step writes one `<match>.npz` per match under
`data/ml/tensors/` containing all (player, round) segments of that match.
This module:

  - scans those files
  - builds a flat per-segment index
  - splits the index either by match (held-out matches, primary metric)
    or by player (held-out players never trained on, stronger metric)
  - z-score normalises each channel using train-set statistics ONLY
    (no test leakage)
  - exposes a torch Dataset that yields (tensor, label_id) for triplet
    training

Labels are integer-encoded steam IDs. Eval code uses the original
steamid string to compute recall@K.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np
import torch
from torch.utils.data import Dataset


@dataclass
class Segment:
    match_id: str
    seg_idx: int
    steamid: str
    round_num: int


@dataclass
class TensorStore:
    """Cache of loaded .npz contents so segments don't re-read the file."""

    by_match: dict[str, np.ndarray] = field(default_factory=dict)

    def get(self, match_id: str, root: Path) -> np.ndarray:
        if match_id not in self.by_match:
            blob = np.load(root / f"{match_id}.npz")
            self.by_match[match_id] = blob["tensors"]  # (N, C, L)
        return self.by_match[match_id]


def scan_tensor_dir(root: Path) -> list[Segment]:
    """Walk every .npz and produce a flat list of segments."""
    out: list[Segment] = []
    files = sorted(root.glob("*.npz"))
    for path in files:
        try:
            blob = np.load(path, mmap_mode="r")
            steamids = blob["steamids"]
            rounds = blob["rounds"]
            match_arr = blob["match"]
        except Exception:
            continue
        match_id = str(match_arr[0]) if match_arr.size else path.stem
        for i, (sid, rn) in enumerate(zip(steamids, rounds)):
            out.append(
                Segment(match_id=match_id, seg_idx=int(i), steamid=str(sid), round_num=int(rn))
            )
    return out


# ---------------------------------------------------------------------------
# Splits
# ---------------------------------------------------------------------------


def split_by_match(
    segments: list[Segment],
    *,
    test_fraction: float = 0.2,
    seed: int = 0,
) -> tuple[list[Segment], list[Segment]]:
    """Random match-level split. Same players may appear in both sides;
    that's the eval that mirrors what `measure_recall.py` does today."""
    matches = sorted({s.match_id for s in segments})
    rng = np.random.default_rng(seed)
    rng.shuffle(matches)
    n_test = max(1, int(round(len(matches) * test_fraction)))
    test_matches = set(matches[:n_test])
    train = [s for s in segments if s.match_id not in test_matches]
    test = [s for s in segments if s.match_id in test_matches]
    return train, test


def split_by_player(
    segments: list[Segment],
    *,
    test_fraction: float = 0.2,
    seed: int = 0,
    min_matches_for_test: int = 2,
) -> tuple[list[Segment], list[Segment]]:
    """Stronger split: held-out players never appear in training. To keep
    recall measurable, only consider as eligible-for-test the players who
    have at least `min_matches_for_test` distinct matches.
    """
    by_player_matches: dict[str, set[str]] = {}
    for s in segments:
        by_player_matches.setdefault(s.steamid, set()).add(s.match_id)
    eligible = sorted(
        sid for sid, ms in by_player_matches.items() if len(ms) >= min_matches_for_test
    )
    rng = np.random.default_rng(seed)
    rng.shuffle(eligible)
    n_test = max(1, int(round(len(eligible) * test_fraction)))
    test_players = set(eligible[:n_test])
    train = [s for s in segments if s.steamid not in test_players]
    test = [s for s in segments if s.steamid in test_players]
    return train, test


# ---------------------------------------------------------------------------
# Channel-wise z-score (train statistics only)
# ---------------------------------------------------------------------------


def compute_channel_stats(
    segments: list[Segment],
    *,
    tensor_root: Path,
    store: TensorStore,
    max_samples: int = 2000,
) -> tuple[np.ndarray, np.ndarray]:
    """Mean/std per channel computed over a random subsample of train tensors.

    We avoid stats leakage by ensuring this is called on the TRAIN segments
    only and the resulting (mean, std) are then applied to both train and
    test.
    """
    if not segments:
        return np.zeros(1, dtype=np.float32), np.ones(1, dtype=np.float32)
    rng = np.random.default_rng(0)
    pick = segments if len(segments) <= max_samples else [
        segments[i] for i in rng.choice(len(segments), max_samples, replace=False)
    ]
    arrays = []
    for seg in pick:
        tensors = store.get(seg.match_id, tensor_root)
        arrays.append(tensors[seg.seg_idx])  # (C, L)
    stacked = np.stack(arrays, axis=0)  # (N, C, L)
    mean = stacked.mean(axis=(0, 2)).astype(np.float32)
    std = stacked.std(axis=(0, 2)).astype(np.float32)
    std = np.where(std < 1e-6, 1.0, std).astype(np.float32)
    return mean, std


# ---------------------------------------------------------------------------
# Torch Dataset
# ---------------------------------------------------------------------------


class MotorSegmentDataset(Dataset):
    """Yields (tensor, label_id, steamid_str, match_id). `label_id` is an
    integer compatible with pytorch-metric-learning losses. `steamid_str`
    and `match_id` are kept for eval (recall computation needs the real
    identities).
    """

    def __init__(
        self,
        segments: list[Segment],
        *,
        tensor_root: Path,
        label_to_id: dict[str, int],
        mean: np.ndarray,
        std: np.ndarray,
        store: TensorStore | None = None,
    ) -> None:
        self.segments = segments
        self.tensor_root = tensor_root
        self.label_to_id = label_to_id
        self.mean = mean.astype(np.float32)
        self.std = std.astype(np.float32)
        self.store = store or TensorStore()

    def __len__(self) -> int:
        return len(self.segments)

    def __getitem__(self, idx: int):
        seg = self.segments[idx]
        tensors = self.store.get(seg.match_id, self.tensor_root)
        arr = tensors[seg.seg_idx].astype(np.float32)
        # Per-channel z-score using train stats.
        arr = (arr - self.mean[:, None]) / self.std[:, None]
        return (
            torch.from_numpy(arr),
            self.label_to_id.get(seg.steamid, -1),
            seg.steamid,
            seg.match_id,
        )


def build_label_map(segments: Iterable[Segment]) -> dict[str, int]:
    """Stable integer labels for steamids in the input set."""
    return {sid: i for i, sid in enumerate(sorted({s.steamid for s in segments}))}
