"""Final cross-game proxy: mouse-only encoder + per-segment magnitude
removal at eval. The closest we can get to cross-game conditions without
actual GTA data — strips away both the game-specific channels (movement,
firing) and the absolute mouse magnitude (sens / DPI signature)."""
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.ml.dataset import (
    MotorSegmentDataset, TensorStore, build_label_map,
    compute_channel_stats, scan_tensor_dir, split_by_player,
)
from hagstrust.ml.encoder import MotorEncoder
from hagstrust.ml.train import _collate

TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"
CKPT = ROOT / "data" / "ml" / "checkpoints" / "motor_encoder_by_player_mouseonly.pt"

MOUSE = (0, 1, 2, 3)


class MouseOnlyDataset(Dataset):
    def __init__(self, inner):
        self.inner = inner

    def __len__(self):
        return len(self.inner)

    def __getitem__(self, idx):
        t, lbl, s, m = self.inner[idx]
        return t[list(MOUSE)], lbl, s, m


def pool(emb, sids, mids):
    g = defaultdict(list)
    for i, (s, m) in enumerate(zip(sids, mids)):
        g[(s, m)].append(i)
    out, ps, pm = [], [], []
    for (s, m), idxs in g.items():
        v = emb[idxs].mean(axis=0)
        v /= np.linalg.norm(v) + 1e-12
        out.append(v)
        ps.append(s)
        pm.append(m)
    return np.asarray(out, dtype=np.float32), ps, pm


def recall(pooled, p_sid, p_mid, ks=(1, 3, 5, 10)):
    sim = pooled @ pooled.T
    np.fill_diagonal(sim, -np.inf)
    matches_by_player = defaultdict(set)
    for s, m in zip(p_sid, p_mid):
        matches_by_player[s].add(m)
    eligible = {s for s, ms in matches_by_player.items() if len(ms) >= 2}
    hits = {k: 0 for k in ks}
    n = 0
    max_k = max(ks)
    for q in range(len(pooled)):
        if p_sid[q] not in eligible:
            continue
        n += 1
        top = np.argpartition(-sim[q], max_k)[:max_k]
        top = top[np.argsort(-sim[q][top])]
        for k in ks:
            for i in top[:k]:
                if p_sid[i] == p_sid[q] and p_mid[i] != p_mid[q]:
                    hits[k] += 1
                    break
    return {f"@{k}": (hits[k] / n if n else 0.0) for k in ks} | {"n_queries": n}


def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    ckpt = torch.load(CKPT, map_location=device, weights_only=False)

    segs = scan_tensor_dir(TENSOR_ROOT)
    train, test = split_by_player(segs, test_fraction=0.2, seed=0)
    store = TensorStore()
    mean, std = compute_channel_stats(train, tensor_root=TENSOR_ROOT, store=store)
    label_map = build_label_map(train)

    inner = MotorSegmentDataset(test, tensor_root=TENSOR_ROOT, label_to_id=label_map,
                                mean=mean, std=std, store=store)
    ds = MouseOnlyDataset(inner)
    loader = DataLoader(ds, batch_size=256, shuffle=False, collate_fn=_collate)

    model = MotorEncoder(in_channels=len(MOUSE), embed_dim=128).to(device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    print("=== cross-game proxy: mouse-only encoder + magnitude removed ===")
    print(f"  trained on channels: {MOUSE} = (d_yaw, d_pitch, d2_yaw, d2_pitch)")

    def eval_with(unit_var: bool):
        chunks, sids, mids = [], [], []
        with torch.no_grad():
            for tensors, _, s, m in loader:
                tensors = tensors.to(device, non_blocking=True).clone()
                if unit_var:
                    std_per = tensors.std(dim=2, keepdim=True)
                    tensors = tensors / std_per.clamp_min(1e-3)
                emb = model(tensors).cpu().numpy()
                chunks.append(emb)
                sids.extend(s)
                mids.extend(m)
        emb_all = np.concatenate(chunks, axis=0)
        p, ps, pm = pool(emb_all, sids, mids)
        return recall(p, ps, pm)

    ref = eval_with(unit_var=False)
    proxy = eval_with(unit_var=True)
    print(f"\n  reference (mouse-only as trained):       {ref}")
    print(f"  + magnitude-removed (sens/DPI stripped): {proxy}")
    print(f"\n  delta @5: {proxy['@5'] - ref['@5']:+.3f}")
    print(f"\n  This is the closest CS-only proxy for cross-game conditions:")
    print(f"  - channels limited to mouse motion only (transfers across games)")
    print(f"  - per-segment unit-variance (removes the absolute sens/DPI)")


if __name__ == "__main__":
    main()
