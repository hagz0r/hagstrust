"""Round-three audit — channel-isolation and magnitude-removal probes.

The remaining big question after v1/v2: is the encoder identifying
players by *what they do* (motor shape — would transfer to other games)
or by *their physical setup* (sens/DPI fingerprint that's CS-specific)?

This script runs four targeted probes:

  H. Inverse ablation — keep ONLY one motor channel (zero the other 6).
     Shows how much identity-signal each channel carries in isolation
     under the trained encoder.

  I. Channel-pair-only — keep mouse-only (d_yaw, d_pitch, d2_yaw,
     d2_pitch) vs movement-only (speed, v_z) vs firing-only. Which
     subsystem carries identity?

  J. Magnitude-removal — per-(segment, channel) normalise to unit
     variance before forward. Removes the absolute scale of each motor
     channel (the "sensitivity / DPI" fingerprint) while preserving the
     shape (pattern of acceleration/deceleration, micro-corrections).
     If recall survives, identity is in shape, not in magnitude.

  K. Train-set recall — embed train segments and run recall@5 on a
     mean-pooled train pool. Sanity: should be near-perfect because the
     model saw these labels. If it isn't, the model is broken.

Run:
  python scripts/audit_motor_encoder_v3.py --checkpoint by_player
"""
from __future__ import annotations

import argparse
import json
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
    TensorStore,
    build_label_map,
    compute_channel_stats,
    scan_tensor_dir,
    split_by_match,
    split_by_player,
)
from hagstrust.ml.encoder import MotorEncoder
from hagstrust.ml.train import _collate

TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"
CHECKPOINT_DIR = ROOT / "data" / "ml" / "checkpoints"
REPORT_DIR = ROOT / "data" / "ml"
CHANNEL_NAMES = ("d_yaw", "d_pitch", "d2_yaw", "d2_pitch", "speed", "v_z", "firing")


def _build_loader(segments, label_map, mean, std, batch_size=256):
    ds = MotorSegmentDataset(
        segments,
        tensor_root=TENSOR_ROOT,
        label_to_id=label_map,
        mean=mean,
        std=std,
        store=TensorStore(),
    )
    return DataLoader(
        ds, batch_size=batch_size, shuffle=False, collate_fn=_collate, num_workers=0
    )


def _embed(model, loader, device, *, keep_channels=None, zero_channels=None,
           unit_var_per_seg=False):
    """Embed all segments.

    keep_channels: if given, set to zero every channel NOT in this set.
    zero_channels: if given, zero these specific channels.
    unit_var_per_seg: divide each (segment, channel) by its own std.
       Removes absolute-magnitude (sens/DPI) but preserves shape.
    """
    model.eval()
    chunks, sids, mids = [], [], []
    with torch.no_grad():
        for tensors, _labels, s, m in loader:
            tensors = tensors.to(device, non_blocking=True)
            tensors = tensors.clone()
            if keep_channels is not None:
                kept = set(keep_channels)
                for ch in range(7):
                    if ch not in kept:
                        tensors[:, ch, :] = 0.0
            if zero_channels:
                for ch in zero_channels:
                    tensors[:, ch, :] = 0.0
            if unit_var_per_seg:
                # tensors: (B, C, L). Compute per-(b, c) std along L,
                # divide. Floor std to keep zero-channels at zero.
                std_per = tensors.std(dim=2, keepdim=True)
                tensors = tensors / std_per.clamp_min(1e-3)
            emb = model(tensors).cpu().numpy()
            chunks.append(emb)
            sids.extend(s)
            mids.extend(m)
    return np.concatenate(chunks, axis=0), sids, mids


def _pool(embeds, sids, mids):
    groups = defaultdict(list)
    for i, (s, m) in enumerate(zip(sids, mids)):
        groups[(s, m)].append(i)
    pooled, p_sid, p_mid = [], [], []
    for (s, m), idxs in groups.items():
        v = embeds[idxs].mean(axis=0)
        v /= np.linalg.norm(v) + 1e-12
        pooled.append(v)
        p_sid.append(s)
        p_mid.append(m)
    return np.asarray(pooled, dtype=np.float32), p_sid, p_mid


def _recall(pooled, p_sid, p_mid, ks=(1, 3, 5, 10)):
    max_k = max(ks)
    sim = pooled @ pooled.T
    np.fill_diagonal(sim, -np.inf)
    matches_by_player = defaultdict(set)
    for s, m in zip(p_sid, p_mid):
        matches_by_player[s].add(m)
    eligible = {s for s, ms in matches_by_player.items() if len(ms) >= 2}
    hits = {k: 0 for k in ks}
    n = 0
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", choices=["by_match", "by_player"], default="by_player")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    ckpt_path = CHECKPOINT_DIR / f"motor_encoder_{args.checkpoint}.pt"
    print(f"=== v3 audit {ckpt_path.name} on {args.device} ===")
    ckpt = torch.load(ckpt_path, map_location=args.device, weights_only=False)
    cfg = ckpt["config"]
    split_name = ckpt["split"]

    segments = scan_tensor_dir(TENSOR_ROOT)
    splitter = split_by_match if split_name == "by_match" else split_by_player
    train, test = splitter(segments, test_fraction=0.2, seed=0)
    store = TensorStore()
    mean, std = compute_channel_stats(train, tensor_root=TENSOR_ROOT, store=store)
    label_map = build_label_map(train)
    model = MotorEncoder(in_channels=7, embed_dim=cfg.get("embed_dim", 128)).to(args.device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    test_loader = _build_loader(test, label_map, mean, std)
    train_loader = _build_loader(train, label_map, mean, std)

    out = {"checkpoint": str(ckpt_path), "split": split_name}

    # Baseline reference (full channels, normal eval).
    print("\nreference: full-channel recall on test...")
    emb_t, sids_t, mids_t = _embed(model, test_loader, args.device)
    pooled_t, p_sid_t, p_mid_t = _pool(emb_t, sids_t, mids_t)
    ref = _recall(pooled_t, p_sid_t, p_mid_t)
    out["reference"] = ref
    print(f"  {ref}")

    # ----------------------------------------- H. inverse ablation (keep ONE)
    print("\n=== H. inverse ablation — keep ONLY one channel ===")
    out["keep_only_one_channel"] = {}
    for ch in range(7):
        emb, s, m = _embed(model, test_loader, args.device, keep_channels=[ch])
        p, ps, pm = _pool(emb, s, m)
        r = _recall(p, ps, pm, ks=(5,))
        out["keep_only_one_channel"][CHANNEL_NAMES[ch]] = r
        print(f"  keep only {CHANNEL_NAMES[ch]:<10}: @5={r['@5']:.3f}")

    # ----------------------------------------- I. channel-group ablations
    print("\n=== I. keep only subsystem ===")
    groups = {
        "mouse_only (yaw+pitch+d2)": [0, 1, 2, 3],
        "mouse_first_order_only (d_yaw+d_pitch)": [0, 1],
        "movement_only (speed+v_z)": [4, 5],
        "firing_only": [6],
        "mouse+movement (no firing)": [0, 1, 2, 3, 4, 5],
        "mouse+firing (no movement)": [0, 1, 2, 3, 6],
    }
    out["group_ablation"] = {}
    for name, chs in groups.items():
        emb, s, m = _embed(model, test_loader, args.device, keep_channels=chs)
        p, ps, pm = _pool(emb, s, m)
        r = _recall(p, ps, pm, ks=(5,))
        out["group_ablation"][name] = r
        print(f"  {name:<42}: @5={r['@5']:.3f}")

    # ----------------------------------------- J. magnitude-removal
    print("\n=== J. magnitude removal (per-segment unit-variance normalisation) ===")
    print("  normalises each (segment, channel) to unit variance — removes")
    print("  the absolute magnitude of motor signal (sens/DPI), keeps the shape.")
    emb_uv, s_uv, m_uv = _embed(model, test_loader, args.device, unit_var_per_seg=True)
    p_uv, ps_uv, pm_uv = _pool(emb_uv, s_uv, m_uv)
    r_uv = _recall(p_uv, ps_uv, pm_uv)
    out["magnitude_removed"] = r_uv
    print(f"  magnitude-removed recall: {r_uv}")
    print(f"  vs reference: @5 {ref['@5']:.3f} -> {r_uv['@5']:.3f}  "
          f"delta = {(r_uv['@5'] - ref['@5']):+.3f}")

    # ----------------------------------------- K. train-set recall (sanity)
    print("\n=== K. train-set recall sanity ===")
    t0 = time.perf_counter()
    emb_tr, sids_tr, mids_tr = _embed(model, train_loader, args.device)
    pooled_tr, ps_tr, pm_tr = _pool(emb_tr, sids_tr, mids_tr)
    r_tr = _recall(pooled_tr, ps_tr, pm_tr)
    out["train_set_recall"] = r_tr
    print(f"  train @5={r_tr['@5']:.3f} (n_queries={r_tr['n_queries']})  "
          f"[{time.perf_counter() - t0:.1f}s]")

    out_path = REPORT_DIR / f"audit_motor_{args.checkpoint}_v3.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nsaved -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
