"""PyTorch Dataset over motor-tensor .npz files + train/test split helpers.

Supports two on-disk layouts transparently:

  Legacy  : data/ml/tensors/<match_external_id>.npz
  Current : data/ml/tensors/<schema_v>/<sha256>.npz
            + data/ml/tensors/<schema_v>/manifest.jsonl

`scan_tensor_dir(root)` detects which layout is present (or both) by:
  1. Walking root/<schema_v>/*.npz via the manifest (new layout).
  2. Falling back to root/*.npz (legacy layout) for any match not found in
     step 1, so existing training runs are not broken before migration.

`TensorStore.get(match_id, root)` resolves match_id to a file path using
the mapping built by `scan_tensor_dir`.  Both layouts produce the same
Segment list — callers see only human-readable match_ids.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np
import torch
from torch.utils.data import Dataset

from hagstrust.ml.motor_channels import TENSOR_SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Manifest helpers
# ---------------------------------------------------------------------------


def _load_manifest(schema_dir: Path) -> dict[str, Path]:
    """Read manifest.jsonl and return {match_external_id: sha_npz_path}."""
    manifest = schema_dir / "manifest.jsonl"
    if not manifest.exists():
        return {}
    mapping: dict[str, Path] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        mid = obj.get("match_external_id")
        sha = obj.get("sha256")
        if mid and sha:
            # Later manifest entries (re-runs) overwrite earlier ones.
            mapping[mid] = schema_dir / f"{sha}.npz"
    return mapping


# ---------------------------------------------------------------------------
# Core data structures
# ---------------------------------------------------------------------------


@dataclass
class Segment:
    match_id: str
    seg_idx: int
    steamid: str
    round_num: int


@dataclass
class TensorStore:
    """Cache of loaded .npz 'tensors' arrays, keyed by match_id.

    path_map must be populated before the first call to get() if the new
    content-addressed layout is in use.  scan_tensor_dir() returns a
    pre-populated TensorStore via its second return value.
    """

    by_match: dict[str, np.ndarray] = field(default_factory=dict)
    # match_id → absolute path to the .npz file (handles sha-keyed layout)
    path_map: dict[str, Path] = field(default_factory=dict)

    def get(self, match_id: str, root: Path) -> np.ndarray:
        if match_id not in self.by_match:
            path = self.path_map.get(match_id) or (root / f"{match_id}.npz")
            blob = np.load(path)
            self.by_match[match_id] = blob["tensors"]  # (N, C, L)
        return self.by_match[match_id]


# ---------------------------------------------------------------------------
# Directory scanner
# ---------------------------------------------------------------------------


def scan_tensor_dir(root: Path) -> list[Segment]:
    """Walk every .npz and produce a flat list of Segments.

    Prefers the new schema-versioned layout (root/<schema_v>/<sha>.npz via
    manifest.jsonl); falls back to the legacy root/<match_id>.npz layout for
    any file not captured by the manifest.  Returns a simple list — callers
    that also need the path_map should call scan_tensor_dir_with_store().
    """
    segments, _ = scan_tensor_dir_with_store(root)
    return segments


def scan_tensor_dir_with_store(root: Path) -> tuple[list[Segment], TensorStore]:
    """Like scan_tensor_dir but also returns a TensorStore with path_map set."""
    store = TensorStore()
    out: list[Segment] = []
    seen_match_ids: set[str] = set()

    # ---- new layout: schema-versioned subdirectory -------------------------
    schema_dir = root / TENSOR_SCHEMA_VERSION
    if schema_dir.is_dir():
        manifest_map = _load_manifest(schema_dir)
        # Walk via manifest so we always use the human-readable match_id.
        for match_id, npz_path in sorted(manifest_map.items()):
            if not npz_path.exists():
                continue
            try:
                blob = np.load(npz_path, mmap_mode="r")
                steamids = blob["steamids"]
                rounds = blob["rounds"]
            except Exception:
                continue
            store.path_map[match_id] = npz_path
            seen_match_ids.add(match_id)
            for i, (sid, rn) in enumerate(zip(steamids, rounds)):
                out.append(
                    Segment(
                        match_id=match_id,
                        seg_idx=int(i),
                        steamid=str(sid),
                        round_num=int(rn),
                    )
                )

    # ---- legacy layout: root/*.npz -----------------------------------------
    for path in sorted(root.glob("*.npz")):
        try:
            blob = np.load(path, mmap_mode="r")
            steamids = blob["steamids"]
            rounds = blob["rounds"]
            match_arr = blob["match"]
        except Exception:
            continue
        match_id = str(match_arr[0]) if match_arr.size else path.stem
        if match_id in seen_match_ids:
            # Already captured from the new layout — skip legacy duplicate.
            continue
        store.path_map[match_id] = path
        seen_match_ids.add(match_id)
        for i, (sid, rn) in enumerate(zip(steamids, rounds)):
            out.append(
                Segment(
                    match_id=match_id,
                    seg_idx=int(i),
                    steamid=str(sid),
                    round_num=int(rn),
                )
            )

    return out, store


# ---------------------------------------------------------------------------
# Splits
# ---------------------------------------------------------------------------


def split_by_match(
    segments: list[Segment],
    *,
    test_fraction: float = 0.2,
    seed: int = 0,
) -> tuple[list[Segment], list[Segment]]:
    """Random match-level split."""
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
    """Stronger split: held-out players never appear in training."""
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
    """Mean/std per channel from a random subsample of train tensors."""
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
    """Yields (tensor, label_id, steamid_str, match_id)."""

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
