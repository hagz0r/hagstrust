"""Precompute the embedding atlas for the frontend visualisation.

For every (steamid, match) in `data/ml/tensors/`:
  1. Embed all of the player's round-segments in that match using the
     canonical full-7-channel motor encoder.
  2. Mean-pool to a single 128-d vector per (steamid, match).
  3. Reduce all pooled vectors to 2-D via UMAP for the frontend scatter.

Output: `data/ml/atlas.json` (one JSON document, ~1-2 MB for 1810 points)

  {
    "version": 1,
    "checkpoint": "motor_encoder_by_player.pt",
    "n_points": 1810,
    "n_players": 121,
    "embedding_dim": 128,
    "points": [
      {"steamid": "76561197...", "match_id": "team-vs-team-m1-map",
       "x": 1.23, "y": -0.45, "n_segments": 23},
      ...
    ]
  }

Also emits `data/ml/atlas_embeddings.npz` with the full 128-d pooled
vectors keyed in row-order to `points` for downstream nearest-neighbour
lookup at runtime (smaller and faster than re-embedding every request).
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.ml.dataset import (
    MotorSegmentDataset,
    build_label_map,
    compute_channel_stats,
    scan_tensor_dir_with_store,
    split_by_player,
)
from hagstrust.ml.encoder import MotorEncoder
from hagstrust.ml.train import _collate

TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"
CHECKPOINT = ROOT / "data" / "ml" / "checkpoints" / "motor_encoder_by_player.pt"
ATLAS_JSON = ROOT / "data" / "ml" / "atlas.json"
ATLAS_EMBEDDINGS = ROOT / "data" / "ml" / "atlas_embeddings.npz"


def main() -> int:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"=== precomputing atlas on {device} ===")

    if not CHECKPOINT.exists():
        print(f"missing checkpoint: {CHECKPOINT}", file=sys.stderr)
        return 1

    print(f"loading checkpoint {CHECKPOINT.name}...")
    ckpt = torch.load(CHECKPOINT, map_location=device, weights_only=False)
    cfg = ckpt["config"]

    print("scanning tensors...")
    t0 = time.perf_counter()
    segments, store = scan_tensor_dir_with_store(TENSOR_ROOT)
    print(
        f"  {len(segments)} segments across "
        f"{len({s.match_id for s in segments})} matches, "
        f"{len({s.steamid for s in segments})} players  "
        f"[{time.perf_counter() - t0:.1f}s]"
    )

    # Use the same train/test split (by_player, seed=0) as the canonical
    # model — this ensures z-score stats match what the encoder was
    # trained with.
    train, _test = split_by_player(segments, test_fraction=0.2, seed=0)
    mean, std = compute_channel_stats(train, tensor_root=TENSOR_ROOT, store=store)

    # Build a label map covering ALL players (train + test) so the
    # dataset returns labels for every segment.  Pass the pre-populated
    # store so it uses path_map for sha-keyed lookups.
    label_map = build_label_map(segments)
    ds = MotorSegmentDataset(
        segments,
        tensor_root=TENSOR_ROOT,
        label_to_id=label_map,
        mean=mean,
        std=std,
        store=store,
    )
    loader = DataLoader(ds, batch_size=256, shuffle=False, collate_fn=_collate)

    print("\nloading model + embedding all segments...")
    model = MotorEncoder(in_channels=7, embed_dim=cfg.get("embed_dim", 128)).to(device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    chunks, sids, mids = [], [], []
    t0 = time.perf_counter()
    with torch.no_grad():
        for tensors, _labels, s, m in loader:
            tensors = tensors.to(device, non_blocking=True)
            emb = model(tensors).cpu().numpy()
            chunks.append(emb)
            sids.extend(s)
            mids.extend(m)
    embeddings = np.concatenate(chunks, axis=0)
    print(
        f"  embedded {len(embeddings)} segments  "
        f"[{time.perf_counter() - t0:.1f}s]"
    )

    # Mean-pool per (steamid, match_id), re-normalise (cosine domain).
    print("\nmean-pooling per (steamid, match)...")
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, (s, m) in enumerate(zip(sids, mids)):
        groups[(s, m)].append(i)

    pooled = np.zeros((len(groups), embeddings.shape[1]), dtype=np.float32)
    point_meta: list[dict] = []
    for row, ((sid, mid), idxs) in enumerate(sorted(groups.items())):
        v = embeddings[idxs].mean(axis=0)
        v /= np.linalg.norm(v) + 1e-12
        pooled[row] = v
        point_meta.append({"steamid": sid, "match_id": mid, "n_segments": len(idxs)})
    print(f"  {len(pooled)} pooled (steamid, match) points")

    # UMAP projection — single deterministic seed so the layout is stable
    # across reruns. Sane defaults for ~2k points / 128-d unit vectors.
    print("\nrunning UMAP to 2-D...")
    t0 = time.perf_counter()
    import umap  # imported here so the script still scans the corpus if umap isn't installed

    reducer = umap.UMAP(
        n_neighbors=15,
        min_dist=0.1,
        metric="cosine",
        random_state=42,
    )
    coords = reducer.fit_transform(pooled).astype(np.float32)
    print(f"  UMAP done  [{time.perf_counter() - t0:.1f}s]")

    # Stable point payload.
    points = []
    for meta, (x, y) in zip(point_meta, coords):
        points.append(
            {
                "steamid": meta["steamid"],
                "match_id": meta["match_id"],
                "x": float(x),
                "y": float(y),
                "n_segments": meta["n_segments"],
            }
        )

    atlas = {
        "version": 1,
        "checkpoint": CHECKPOINT.name,
        "embedding_dim": int(embeddings.shape[1]),
        "n_points": len(points),
        "n_players": len({p["steamid"] for p in points}),
        "n_matches": len({p["match_id"] for p in points}),
        "umap_config": {
            "n_neighbors": 15,
            "min_dist": 0.1,
            "metric": "cosine",
            "random_state": 42,
        },
        "points": points,
    }
    # Write atomically: serialise to a sibling .tmp file then rename into
    # place.  os.replace() is atomic on Windows (NTFS) and POSIX alike, so
    # a concurrent FastAPI reader can never observe a partial file.
    atlas_tmp = ATLAS_JSON.with_suffix(".json.tmp")
    atlas_tmp.write_text(json.dumps(atlas, separators=(",", ":")), encoding="utf-8")
    os.replace(atlas_tmp, ATLAS_JSON)
    print(f"\nsaved -> {ATLAS_JSON}  ({ATLAS_JSON.stat().st_size / 1024:.0f} KB)")

    # Embeddings for runtime nearest-neighbour lookup. Row order matches
    # points[] above.
    np.savez_compressed(
        ATLAS_EMBEDDINGS,
        embeddings=pooled,
        steamids=np.array([p["steamid"] for p in points], dtype="<U24"),
        match_ids=np.array([p["match_id"] for p in points], dtype="<U200"),
    )
    print(
        f"saved -> {ATLAS_EMBEDDINGS}  "
        f"({ATLAS_EMBEDDINGS.stat().st_size / 1024:.0f} KB)"
    )

    print("\ndone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
