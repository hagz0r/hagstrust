"""Round-two audit — the stress tests.

Builds on audit_motor_encoder.py. Adds the diagnostics that probe whether
the model is doing real work vs. exploiting some leakage we haven't named:

  A. Shuffle-control — randomly permute steamid labels in the test set.
     If the recall stays high, something other than identity is being
     matched (server fingerprint, match metadata, anything index-shaped).
     Expected: recall collapses to chance.

  B. Random-vector baseline — replace the encoder's embeddings with
     random unit vectors. Establishes the chance recall@K for this exact
     pool composition (no learned signal at all).

  C. Per-channel ablation at eval — zero each motor channel one at a
     time and observe the recall drop. Reveals which channels carry
     identity. If `firing` (channel 6) dominates we have role-fingerprint
     concerns. If `speed`/`v_z` dominate we have movement-style. If
     `d_yaw`/`d_pitch` dominate we have aim-style (best for cross-game).

  D. Multi-seed split — re-run the held-out evaluation under 3 different
     RNG seeds (only the eval; the model is the already-trained checkpoint
     so seed only changes which test segments enter the pool). If recall
     swings >5pp across seeds, the 99% number was a lucky split.

  E. Hit-rank distribution — for every query that does hit @10, what was
     the rank? Tight distribution at rank-1 = confident model. Hits
     spread out across ranks 2-10 = barely matching.

  F. Score margin — for every query, the gap between the top-1 cosine
     similarity and the top-10 cosine similarity. Larger gap = more
     confident.

  G. Open-set distractors — add train players' embeddings to the eval
     index. The query is still a held-out (player, match) but the search
     pool now includes hundreds of train-side identities as distractors.
     This mirrors the deployment scenario: in production we'd compare a
     new player's embedding against ALL stored players, not just other
     held-out players.

Run:
  python scripts/audit_motor_encoder_v2.py --checkpoint by_player
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.ml.dataset import (
    MotorSegmentDataset,
    Segment,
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
    store = TensorStore()
    ds = MotorSegmentDataset(
        segments,
        tensor_root=TENSOR_ROOT,
        label_to_id=label_map,
        mean=mean,
        std=std,
        store=store,
    )
    return DataLoader(
        ds, batch_size=batch_size, shuffle=False, collate_fn=_collate, num_workers=0
    )


def _embed_all(model, loader, device, *, ablate_channels=None):
    """ablate_channels: iterable of channel indices to zero before forward."""
    model.eval()
    chunks, all_sids, all_mids = [], [], []
    with torch.no_grad():
        for tensors, _labels, sids, mids in loader:
            tensors = tensors.to(device, non_blocking=True)
            if ablate_channels:
                tensors = tensors.clone()
                for ch in ablate_channels:
                    tensors[:, ch, :] = 0.0
            emb = model(tensors).cpu().numpy()
            chunks.append(emb)
            all_sids.extend(sids)
            all_mids.extend(mids)
    return np.concatenate(chunks, axis=0), all_sids, all_mids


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


def _recall_at_k(query, q_sid, q_mid, idx, i_sid, i_mid, *, ks=(1, 3, 5, 10),
                 eligible_only_self=True):
    """Eligible queries = those whose player has >= 2 matches in INDEX pool.
    If eligible_only_self=True, query and index are the same (mask self)."""
    max_k = max(ks)
    sim = query @ idx.T
    if eligible_only_self:
        np.fill_diagonal(sim, -np.inf)

    matches_by_player = defaultdict(set)
    for s, m in zip(i_sid, i_mid):
        matches_by_player[s].add(m)
    eligible = {s for s, ms in matches_by_player.items() if len(ms) >= 2}

    hits = {k: 0 for k in ks}
    n = 0
    for q in range(len(query)):
        if q_sid[q] not in eligible:
            continue
        n += 1
        top = np.argpartition(-sim[q], max_k)[:max_k]
        top = top[np.argsort(-sim[q][top])]
        for k in ks:
            for i in top[:k]:
                if i_sid[i] == q_sid[q] and i_mid[i] != q_mid[q]:
                    hits[k] += 1
                    break
    return {f"@{k}": (hits[k] / n if n else 0.0) for k in ks} | {"n_queries": n}


def _hit_rank_and_margins(query, q_sid, q_mid, idx, i_sid, i_mid):
    """For each eligible query: rank of first hit (1..N) or None; cosine gap
    between top-1 and top-10 (confidence proxy)."""
    sim = query @ idx.T
    same_storage = query is idx
    if same_storage:
        np.fill_diagonal(sim, -np.inf)
    matches_by_player = defaultdict(set)
    for s, m in zip(i_sid, i_mid):
        matches_by_player[s].add(m)
    eligible = {s for s, ms in matches_by_player.items() if len(ms) >= 2}

    ranks, margins = [], []
    for q in range(len(query)):
        if q_sid[q] not in eligible:
            continue
        order = np.argsort(-sim[q])
        # top-1 vs top-10 cosine gap on the eligible neighbours.
        top10 = order[:10]
        margins.append(float(sim[q][top10[0]] - sim[q][top10[-1]]))
        hit_rank = None
        for r, i in enumerate(order, start=1):
            if i_sid[i] == q_sid[q] and i_mid[i] != q_mid[q]:
                hit_rank = r
                break
        ranks.append(hit_rank if hit_rank is not None else len(order))
    return ranks, margins


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", choices=["by_match", "by_player"], default="by_player")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    ckpt_path = CHECKPOINT_DIR / f"motor_encoder_{args.checkpoint}.pt"
    print(f"=== v2 audit {ckpt_path.name} on {args.device} ===")
    ckpt = torch.load(ckpt_path, map_location=args.device, weights_only=False)
    cfg = ckpt["config"]
    split_name = ckpt["split"]
    print(f"  split={split_name}")

    segments = scan_tensor_dir(TENSOR_ROOT)
    splitter = split_by_match if split_name == "by_match" else split_by_player

    out = {"checkpoint": str(ckpt_path), "split": split_name, "config": cfg}

    # -------------------------------------------------------- main run, seed=0
    train, test = splitter(segments, test_fraction=0.2, seed=0)
    print(f"  seed=0  train={len(train)}  test={len(test)}")
    store = TensorStore()
    mean, std = compute_channel_stats(train, tensor_root=TENSOR_ROOT, store=store)
    label_map = build_label_map(train)
    model = MotorEncoder(in_channels=7, embed_dim=cfg.get("embed_dim", 128)).to(args.device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    test_loader = _build_loader(test, label_map, mean, std)
    train_loader = _build_loader(train, label_map, mean, std)

    t0 = time.perf_counter()
    embeds_t, sids_t, mids_t = _embed_all(model, test_loader, args.device)
    pooled_t, p_sid_t, p_mid_t = _pool(embeds_t, sids_t, mids_t)
    print(f"  test pool: {len(pooled_t)} entries  [{time.perf_counter() - t0:.1f}s]")

    # ----------------------------------------- A. shuffle-control
    print("\n=== A. shuffle-control (random permutation of steamid labels) ===")
    rng = np.random.default_rng(0)
    perm = rng.permutation(len(p_sid_t))
    shuffled_sid = [p_sid_t[i] for i in perm]
    res = _recall_at_k(pooled_t, shuffled_sid, p_mid_t, pooled_t, shuffled_sid, p_mid_t)
    out["shuffle_control"] = res
    print(f"  shuffled labels: {res}")

    # ----------------------------------------- B. random embeddings
    print("\n=== B. random-vector baseline (no encoder at all) ===")
    rng = np.random.default_rng(1)
    random_emb = rng.normal(size=pooled_t.shape).astype(np.float32)
    random_emb /= np.linalg.norm(random_emb, axis=1, keepdims=True) + 1e-12
    res = _recall_at_k(random_emb, p_sid_t, p_mid_t, random_emb, p_sid_t, p_mid_t)
    out["random_vec_baseline"] = res
    print(f"  random unit vecs: {res}")

    # ----------------------------------------- C. per-channel ablation
    print("\n=== C. per-channel ablation (zero each channel) ===")
    out["per_channel_ablation"] = {}
    for ch in range(7):
        embeds_ab, sids_ab, mids_ab = _embed_all(
            model, test_loader, args.device, ablate_channels=[ch]
        )
        pooled_ab, p_sid_ab, p_mid_ab = _pool(embeds_ab, sids_ab, mids_ab)
        res = _recall_at_k(pooled_ab, p_sid_ab, p_mid_ab, pooled_ab, p_sid_ab, p_mid_ab,
                           ks=(5,))
        out["per_channel_ablation"][CHANNEL_NAMES[ch]] = res
        print(f"  zero {CHANNEL_NAMES[ch]:<10}: @5={res['@5']:.3f}")

    # ----------------------------------------- D. multi-seed split
    print("\n=== D. multi-seed (re-split test under seeds 0..4) ===")
    out["multi_seed"] = {}
    for seed in [0, 1, 2, 3, 4]:
        tr, te = splitter(segments, test_fraction=0.2, seed=seed)
        loader = _build_loader(te, label_map, mean, std)
        emb_s, sid_s, mid_s = _embed_all(model, loader, args.device)
        pool_s, ps_s, pm_s = _pool(emb_s, sid_s, mid_s)
        res = _recall_at_k(pool_s, ps_s, pm_s, pool_s, ps_s, pm_s)
        out["multi_seed"][str(seed)] = res
        print(f"  seed={seed}: @1={res['@1']:.3f} @5={res['@5']:.3f} "
              f"@10={res['@10']:.3f} (n={res['n_queries']})")

    # ----------------------------------------- E. hit-rank distribution / F. margins
    print("\n=== E/F. hit-rank distribution + score margins ===")
    ranks, margins = _hit_rank_and_margins(pooled_t, p_sid_t, p_mid_t, pooled_t, p_sid_t, p_mid_t)
    rank_arr = np.array(ranks)
    print(f"  hit-rank: min={rank_arr.min()}  median={np.median(rank_arr):.0f}  "
          f"p75={np.percentile(rank_arr, 75):.0f}  p90={np.percentile(rank_arr, 90):.0f}  "
          f"max={rank_arr.max()}")
    rank_counts = Counter(min(r, 11) for r in ranks)  # bucket 11+ as "11+"
    rank_hist = {str(k): rank_counts[k] for k in sorted(rank_counts)}
    print(f"  hit-rank histogram (1..10, 11+={rank_counts[11]}): {rank_hist}")

    margin_arr = np.array(margins)
    print(f"  top1-top10 cosine gap: min={margin_arr.min():.3f}  "
          f"median={np.median(margin_arr):.3f}  p90={np.percentile(margin_arr, 90):.3f}  "
          f"max={margin_arr.max():.3f}")

    out["hit_rank"] = {
        "histogram_1_to_11+": rank_hist,
        "p50": float(np.median(rank_arr)),
        "p75": float(np.percentile(rank_arr, 75)),
        "p90": float(np.percentile(rank_arr, 90)),
        "max": int(rank_arr.max()),
    }
    out["score_margin_top1_top10"] = {
        "min": float(margin_arr.min()),
        "p50": float(np.median(margin_arr)),
        "p90": float(np.percentile(margin_arr, 90)),
        "max": float(margin_arr.max()),
    }

    # ----------------------------------------- G. open-set with train distractors
    print("\n=== G. open-set: search pool = test + train embeddings ===")
    t0 = time.perf_counter()
    embeds_tr, sids_tr, mids_tr = _embed_all(model, train_loader, args.device)
    pooled_tr, p_sid_tr, p_mid_tr = _pool(embeds_tr, sids_tr, mids_tr)
    print(f"  train pool: {len(pooled_tr)} entries  [{time.perf_counter() - t0:.1f}s]")

    combined_emb = np.concatenate([pooled_t, pooled_tr], axis=0)
    combined_sid = p_sid_t + p_sid_tr
    combined_mid = p_mid_t + p_mid_tr

    # The QUERY set stays the test entries; the INDEX is test+train.
    sim = pooled_t @ combined_emb.T
    # Mask self-matches: each test entry is at index q in combined as well (first N rows).
    for q in range(len(pooled_t)):
        sim[q, q] = -np.inf

    matches_by_player_combined = defaultdict(set)
    for s, m in zip(combined_sid, combined_mid):
        matches_by_player_combined[s].add(m)
    # An eligible test query needs >=2 matches in the COMBINED pool (which is
    # all by_match test queries trivially have if their player is in train;
    # for by_player splits, queries are only eligible if their own held-out
    # player has multiple matches in test).
    ks = (1, 3, 5, 10)
    max_k = max(ks)
    hits = {k: 0 for k in ks}
    n = 0
    eligible_players = {
        s for s, ms in matches_by_player_combined.items() if len(ms) >= 2
    }
    for q in range(len(pooled_t)):
        if p_sid_t[q] not in eligible_players:
            continue
        n += 1
        top = np.argpartition(-sim[q], max_k)[:max_k]
        top = top[np.argsort(-sim[q][top])]
        for k in ks:
            for i in top[:k]:
                if combined_sid[i] == p_sid_t[q] and combined_mid[i] != p_mid_t[q]:
                    hits[k] += 1
                    break
    open_res = {f"@{k}": (hits[k] / n if n else 0.0) for k in ks} | {"n_queries": n}
    out["open_set_with_train_distractors"] = open_res
    print(f"  open-set @5={open_res['@5']:.3f} (search pool={len(combined_emb)}): {open_res}")

    out_path = REPORT_DIR / f"audit_motor_{args.checkpoint}_v2.json"
    out_path.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(f"\nsaved -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
