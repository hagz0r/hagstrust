"""Audit the motor encoder — is recall@5 = 99% real, or is it leakage?

Runs five diagnostics on an existing checkpoint (no retraining):

  1. Per-round recall — drop the mean-pool over (player, match) and treat
     each round embedding as its own query. Tests how much recall depends
     on smoothing across ~50 segments per match.

  2. Pool-size sweep — for each (player, match), keep only K random
     segments before mean-pooling, K ∈ {1, 2, 5, 10, 20, 50, all}.
     Shows how recall scales with pool depth.

  3. Per-player recall breakdown — recall@5 per individual test player.
     Uniform near 100% is suspicious (cluster fingerprint, not identity).
     Realistic data should be heterogeneous (40% — 100% spread).

  4. Firing-channel ablation at eval — zero out channel 6 (firing
     events) before running the model. Tests how much of the signal
     comes from role-stable shooting cadence vs. pure mouse/movement.

  5. Same-map vs cross-map breakdown — match_ids contain the map name
     (e.g. "team-vs-team-m1-ancient"). Split hits into same-map and
     cross-map; if cross-map collapses, the encoder learned map-fingerprint
     (not transferable across games).

  6. Matchup (series) hold-out — match_ids share the "teamA-vs-teamB"
     prefix within a best-of-N series. Re-split test queries so the
     model is queried against players' matches from a DIFFERENT matchup
     (different teams). Tests for series/event leakage at eval time.

Outputs:
  data/ml/audit_motor.json — full numbers
  data/ml/audit_motor.md   — human-readable summary

Run as:
  python scripts/audit_motor_encoder.py --checkpoint by_player
  python scripts/audit_motor_encoder.py --checkpoint by_match
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import defaultdict, Counter
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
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


# match_id format: "<teamA>-vs-<teamB>-m<N>-<map>[-pK]"
MATCHUP_RE = re.compile(r"^(?P<matchup>[a-z0-9-]+?-vs-[a-z0-9-]+?)-m\d+-")
MAP_RE = re.compile(r"-m\d+-(?P<map>[a-z0-9]+)(?:-p\d+)?$")


def _matchup_of(match_id: str) -> str:
    m = MATCHUP_RE.match(match_id)
    return m.group("matchup") if m else match_id


def _map_of(match_id: str) -> str:
    m = MAP_RE.search(match_id)
    return m.group("map") if m else "?"


# -------------------------------------------------------------------- helpers


def _build_test_loader(test_segments, label_map, mean, std, batch_size=256):
    store = TensorStore()
    ds = MotorSegmentDataset(
        test_segments,
        tensor_root=TENSOR_ROOT,
        label_to_id=label_map,
        mean=mean,
        std=std,
        store=store,
    )
    return DataLoader(
        ds, batch_size=batch_size, shuffle=False, collate_fn=_collate, num_workers=0
    )


def _embed_all(model, loader, device, *, ablate_firing: bool = False):
    """Return (embeds[N,D], sids[N], mids[N]). If ablate_firing, zero channel 6 before forward."""
    model.eval()
    chunks, all_sids, all_mids = [], [], []
    with torch.no_grad():
        for tensors, _labels, sids, mids in loader:
            tensors = tensors.to(device, non_blocking=True)
            if ablate_firing:
                tensors = tensors.clone()
                tensors[:, 6, :] = 0.0  # zero firing channel post-z-score
            emb = model(tensors).cpu().numpy()
            chunks.append(emb)
            all_sids.extend(sids)
            all_mids.extend(mids)
    return np.concatenate(chunks, axis=0), all_sids, all_mids


def _recall_at_k(query_vecs, query_sid, query_mid, idx_vecs, idx_sid, idx_mid,
                 *, ks=(1, 3, 5, 10), eligible_filter=None, group_partition=None):
    """Generic recall@K.

    query_* are the query points; idx_* are the search pool.
    A hit at K means: in top-K nearest by cosine of idx, find one where
    sid == query_sid and mid != query_mid.

    If `query_*` is the same object as `idx_*`, self-matches are excluded
    via -inf diagonal trick.

    If `eligible_filter(sid)` returns False, the query is skipped.

    `group_partition(qid, iid)` — optional filter: only count hits where
    the function returns True. Used for same-map / cross-map breakdown.
    """
    max_k = max(ks)
    query_arr = np.asarray(query_vecs, dtype=np.float32)
    idx_arr = np.asarray(idx_vecs, dtype=np.float32)
    sim = query_arr @ idx_arr.T
    same_storage = query_vecs is idx_vecs
    if same_storage:
        np.fill_diagonal(sim, -np.inf)

    hits = {k: 0 for k in ks}
    n_queries = 0
    for q in range(len(query_arr)):
        qsid = query_sid[q]
        if eligible_filter is not None and not eligible_filter(qsid):
            continue
        n_queries += 1
        scores = sim[q].copy()
        # Apply group partition by masking out non-matching neighbours.
        if group_partition is not None:
            mask = np.array(
                [group_partition(q, i) for i in range(len(idx_sid))], dtype=bool
            )
            scores = np.where(mask, scores, -np.inf)
        top = np.argpartition(-scores, max_k)[:max_k]
        top = top[np.argsort(-scores[top])]
        for k in ks:
            for i in top[:k]:
                if idx_sid[i] == qsid and idx_mid[i] != query_mid[q]:
                    hits[k] += 1
                    break
    return {f"@{k}": (hits[k] / n_queries if n_queries else 0.0) for k in ks} | {
        "n_queries": n_queries
    }


def _pool_per_match(embeds, sids, mids):
    """Mean-pool then L2-normalise per (sid, mid)."""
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


def _eligible_set(sids):
    c = Counter(sids)
    return {s for s, n in c.items() if n >= 2}


# ------------------------------------------------- core test implementations


def diag_per_round(embeds, sids, mids, ks=(1, 3, 5, 10)):
    """Each round embedding is its own query — no mean-pool smoothing."""
    eligible = _eligible_set({(s, m) for s, m in zip(sids, mids)})  # dummy
    # Eligible: a query is valid if its player has another match in the pool.
    matches_by_player = defaultdict(set)
    for s, m in zip(sids, mids):
        matches_by_player[s].add(m)
    eligible_players = {s for s, ms in matches_by_player.items() if len(ms) >= 2}
    return _recall_at_k(
        embeds, sids, mids, embeds, sids, mids,
        ks=ks, eligible_filter=lambda s: s in eligible_players,
    )


def diag_pool_size_sweep(embeds, sids, mids, *, ks=(5,), rng_seed=0):
    """For each (sid, mid), sub-sample K segments before mean-pool; report recall@5."""
    rng = np.random.default_rng(rng_seed)
    by_key = defaultdict(list)
    for i, (s, m) in enumerate(zip(sids, mids)):
        by_key[(s, m)].append(i)

    out = {}
    for K in [1, 2, 5, 10, 20, 50, 100, "all"]:
        pooled, p_sid, p_mid = [], [], []
        for (s, m), idxs in by_key.items():
            if K == "all":
                pick = idxs
            else:
                if len(idxs) <= K:
                    pick = idxs
                else:
                    pick = list(rng.choice(idxs, K, replace=False))
            v = embeds[pick].mean(axis=0)
            v /= np.linalg.norm(v) + 1e-12
            pooled.append(v)
            p_sid.append(s)
            p_mid.append(m)
        pooled = np.asarray(pooled, dtype=np.float32)
        eligible = _eligible_set(p_sid)
        res = _recall_at_k(
            pooled, p_sid, p_mid, pooled, p_sid, p_mid,
            ks=ks, eligible_filter=lambda s, e=eligible: s in e,
        )
        out[str(K)] = res
    return out


def diag_per_player_breakdown(pooled, p_sid, p_mid):
    """recall@5 for each player individually."""
    eligible = _eligible_set(p_sid)
    sim = pooled @ pooled.T
    np.fill_diagonal(sim, -np.inf)
    per_player_hits = defaultdict(lambda: [0, 0])  # [hits, queries]
    for q in range(len(pooled)):
        s = p_sid[q]
        if s not in eligible:
            continue
        per_player_hits[s][1] += 1
        top = np.argpartition(-sim[q], 5)[:5]
        top = top[np.argsort(-sim[q][top])]
        for i in top:
            if p_sid[i] == s and p_mid[i] != p_mid[q]:
                per_player_hits[s][0] += 1
                break
    out = {}
    for s, (h, n) in per_player_hits.items():
        out[s] = {"recall@5": h / n, "n_queries": n}
    return out


def diag_map_breakdown(pooled, p_sid, p_mid, ks=(5,)):
    """Same-map vs cross-map hits."""
    eligible = _eligible_set(p_sid)
    maps = [_map_of(m) for m in p_mid]
    same = _recall_at_k(
        pooled, p_sid, p_mid, pooled, p_sid, p_mid,
        ks=ks, eligible_filter=lambda s, e=eligible: s in e,
        group_partition=lambda q, i, mm=maps: mm[q] == mm[i],
    )
    cross = _recall_at_k(
        pooled, p_sid, p_mid, pooled, p_sid, p_mid,
        ks=ks, eligible_filter=lambda s, e=eligible: s in e,
        group_partition=lambda q, i, mm=maps: mm[q] != mm[i],
    )
    return {"same_map": same, "cross_map": cross}


def diag_matchup_breakdown(pooled, p_sid, p_mid, ks=(5,)):
    """Same-matchup vs cross-matchup hits.

    Two maps from the same Bo3 share teams, server, event, ping, hardware
    setup. If recall is high on same-matchup but collapses cross-matchup,
    we are measuring server/series fingerprint rather than identity.
    """
    eligible = _eligible_set(p_sid)
    matchups = [_matchup_of(m) for m in p_mid]
    same = _recall_at_k(
        pooled, p_sid, p_mid, pooled, p_sid, p_mid,
        ks=ks, eligible_filter=lambda s, e=eligible: s in e,
        group_partition=lambda q, i, mu=matchups: mu[q] == mu[i],
    )
    cross = _recall_at_k(
        pooled, p_sid, p_mid, pooled, p_sid, p_mid,
        ks=ks, eligible_filter=lambda s, e=eligible: s in e,
        group_partition=lambda q, i, mu=matchups: mu[q] != mu[i],
    )
    return {"same_matchup": same, "cross_matchup": cross}


# ------------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", choices=["by_match", "by_player"], default="by_player")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    ckpt_path = CHECKPOINT_DIR / f"motor_encoder_{args.checkpoint}.pt"
    print(f"=== auditing checkpoint {ckpt_path.name} on {args.device} ===")
    ckpt = torch.load(ckpt_path, map_location=args.device, weights_only=False)
    cfg = ckpt["config"]
    split = ckpt["split"]
    print(f"  split={split}  config={cfg}")

    # Reproduce the same train/test split that was used during training.
    print("loading segments...")
    segments = scan_tensor_dir(TENSOR_ROOT)
    print(f"  {len(segments)} segments")
    splitter = split_by_match if split == "by_match" else split_by_player
    train, test = splitter(segments, test_fraction=0.2, seed=0)
    print(f"  train={len(train)}  test={len(test)}")

    # Recompute z-score stats from TRAIN (same seed → same picks).
    store = TensorStore()
    mean, std = compute_channel_stats(train, tensor_root=TENSOR_ROOT, store=store)

    label_map = build_label_map(train)
    model = MotorEncoder(in_channels=7, embed_dim=cfg.get("embed_dim", 128)).to(args.device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    test_loader = _build_test_loader(test, label_map, mean, std, batch_size=256)

    print("\nembedding test segments (full)...")
    t0 = time.perf_counter()
    embeds, sids, mids = _embed_all(model, test_loader, args.device)
    print(f"  {len(embeds)} segs  [{time.perf_counter() - t0:.1f}s]")

    pooled, p_sid, p_mid = _pool_per_match(embeds, sids, mids)
    print(f"  {len(pooled)} (sid,mid) pool entries")

    out = {"checkpoint": str(ckpt_path), "split": split, "config": cfg}

    print("\n=== diag 1: per-round eval (NO mean pool) ===")
    out["per_round"] = diag_per_round(embeds, sids, mids)
    print(f"  {out['per_round']}")

    print("\n=== diag 2: pool-size sweep (random subsample per pool) ===")
    out["pool_size_sweep"] = diag_pool_size_sweep(embeds, sids, mids)
    for K, r in out["pool_size_sweep"].items():
        print(f"  K={K:>4}: @5={r['@5']:.3f}  (n_queries={r['n_queries']})")

    print("\n=== diag 3: per-player recall@5 breakdown ===")
    pp = diag_per_player_breakdown(pooled, p_sid, p_mid)
    out["per_player_recall@5"] = pp
    vals = sorted([v["recall@5"] for v in pp.values()])
    if vals:
        print(f"  players={len(vals)}  min={vals[0]:.2f}  p25={vals[len(vals)//4]:.2f}  "
              f"median={vals[len(vals)//2]:.2f}  p75={vals[(3*len(vals))//4]:.2f}  max={vals[-1]:.2f}")
        below_80 = sum(1 for v in vals if v < 0.8)
        print(f"  players with recall@5 < 80%: {below_80}/{len(vals)}")

    print("\n=== diag 4: firing-channel ablation (post-hoc, no retrain) ===")
    t0 = time.perf_counter()
    embeds_nofire, _, _ = _embed_all(model, test_loader, args.device, ablate_firing=True)
    pooled_nofire, _, _ = _pool_per_match(embeds_nofire, sids, mids)
    eligible = _eligible_set(p_sid)
    out["firing_ablated"] = _recall_at_k(
        pooled_nofire, p_sid, p_mid, pooled_nofire, p_sid, p_mid,
        ks=(1, 3, 5, 10), eligible_filter=lambda s, e=eligible: s in e,
    )
    print(f"  with firing zeroed: {out['firing_ablated']}  [{time.perf_counter() - t0:.1f}s]")

    print("\n=== diag 5: same-map vs cross-map (pooled) ===")
    out["map_breakdown"] = diag_map_breakdown(pooled, p_sid, p_mid)
    print(f"  same-map:  {out['map_breakdown']['same_map']}")
    print(f"  cross-map: {out['map_breakdown']['cross_map']}")

    print("\n=== diag 6: same-matchup vs cross-matchup (pooled) ===")
    out["matchup_breakdown"] = diag_matchup_breakdown(pooled, p_sid, p_mid)
    print(f"  same-matchup (Bo3 sibling):   {out['matchup_breakdown']['same_matchup']}")
    print(f"  cross-matchup (other series): {out['matchup_breakdown']['cross_matchup']}")

    # Composition stats — context for the matchup numbers.
    matchup_count = Counter(_matchup_of(m) for m in p_mid)
    map_count = Counter(_map_of(m) for m in p_mid)
    out["meta"] = {
        "n_pool_entries": len(pooled),
        "n_unique_matchups": len(matchup_count),
        "n_unique_maps": len(map_count),
        "matchup_size_distribution": dict(Counter(matchup_count.values())),
    }
    print(f"\n  pool size = {len(pooled)} (sid,mid)")
    print(f"  unique matchups = {len(matchup_count)}")
    print(f"  unique maps = {len(map_count)}")

    out_path = REPORT_DIR / f"audit_motor_{args.checkpoint}.json"
    out_path.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(f"\nsaved -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
