"""Triplet training loop + held-out recall@K evaluation.

Uses pytorch-metric-learning for the loss (TripletMarginLoss) and the
hard miner (BatchHardMiner), and `MPerClassSampler` to ensure each batch
has at least M segments per identity (without this triplet mining is
nearly useless on small batches).

The eval function reproduces the exact same recall@K semantics used by
`scripts/measure_recall.py` — for each held-out (player, match) embedding
(mean of that player's round embeddings in the match), find the K nearest
other (player, match) embeddings; hit if any has the same steamid AND a
different match.
"""
from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from pytorch_metric_learning import losses, miners, samplers
from torch.utils.data import DataLoader

from hagstrust.ml.dataset import (
    MotorSegmentDataset,
    Segment,
    TensorStore,
    build_label_map,
    compute_channel_stats,
)
from hagstrust.ml.encoder import MotorEncoder


@dataclass
class TrainConfig:
    epochs: int = 30
    batch_size: int = 256
    m_per_class: int = 8
    learning_rate: float = 1e-3
    margin: float = 0.2
    embed_dim: int = 128
    weight_decay: float = 1e-5
    num_workers: int = 0  # mmap means workers don't help much and add overhead
    # Loss family: "supcon" (supervised contrastive, no miner, robust on
    # small data) or "triplet" (TripletMarginLoss + BatchHardMiner — prone
    # to embedding collapse on a freshly-init model). Default supcon.
    loss: str = "supcon"
    supcon_temperature: float = 0.1


def _collate(batch):
    tensors = torch.stack([b[0] for b in batch])
    labels = torch.tensor([b[1] for b in batch], dtype=torch.long)
    steamids = [b[2] for b in batch]
    match_ids = [b[3] for b in batch]
    return tensors, labels, steamids, match_ids


def train_encoder(
    train_segments: list[Segment],
    test_segments: list[Segment],
    *,
    tensor_root: Path,
    config: TrainConfig,
    device: str = "cuda",
    eval_every: int = 5,
    log_fn=print,
    store: TensorStore | None = None,
) -> tuple[MotorEncoder, dict]:
    """Train the encoder; return (best_model, metrics_history).

    Pass a pre-populated `store` (from scan_tensor_dir_with_store) to
    resolve sha-keyed tensor paths correctly after migration.
    """
    store = store or TensorStore()

    # Z-score stats from TRAIN ONLY.
    mean, std = compute_channel_stats(train_segments, tensor_root=tensor_root, store=store)
    log_fn(f"channel mean: {mean.tolist()}")
    log_fn(f"channel std:  {std.tolist()}")

    label_map = build_label_map(train_segments)
    log_fn(f"train classes: {len(label_map)}; train segments: {len(train_segments)}")

    train_ds = MotorSegmentDataset(
        train_segments,
        tensor_root=tensor_root,
        label_to_id=label_map,
        mean=mean,
        std=std,
        store=store,
    )
    test_ds = MotorSegmentDataset(
        test_segments,
        tensor_root=tensor_root,
        label_to_id=label_map,  # unseen test ids will become -1; they're filtered in eval
        mean=mean,
        std=std,
        store=store,
    )

    # MPerClassSampler needs labels for every sample, fed as a plain list.
    train_labels = [label_map[s.steamid] for s in train_segments]
    sampler = samplers.MPerClassSampler(
        labels=train_labels,
        m=config.m_per_class,
        batch_size=config.batch_size,
        length_before_new_iter=len(train_segments),
    )

    train_loader = DataLoader(
        train_ds,
        batch_size=config.batch_size,
        sampler=sampler,
        collate_fn=_collate,
        num_workers=config.num_workers,
        drop_last=True,
    )
    test_loader = DataLoader(
        test_ds,
        batch_size=config.batch_size,
        shuffle=False,
        collate_fn=_collate,
        num_workers=config.num_workers,
    )

    model = MotorEncoder(in_channels=7, embed_dim=config.embed_dim).to(device)
    log_fn(f"model params: {model.num_parameters:,}")
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=config.epochs)

    if config.loss == "triplet":
        loss_fn = losses.TripletMarginLoss(margin=config.margin)
        miner = miners.BatchHardMiner()
    elif config.loss == "supcon":
        loss_fn = losses.SupConLoss(temperature=config.supcon_temperature)
        miner = None
    else:
        raise ValueError(f"unknown loss {config.loss!r}")

    history = {
        "loss_per_epoch": [],
        "recall_per_epoch": [],  # list of dicts {@1, @3, @5, @10, epoch}
        "best_recall@5": -1.0,
        "best_epoch": -1,
        "config": config.__dict__,
    }
    best_state = None

    for epoch in range(1, config.epochs + 1):
        model.train()
        t0 = time.perf_counter()
        running = 0.0
        n_batches = 0
        for tensors, labels, _sids, _mids in train_loader:
            tensors = tensors.to(device, non_blocking=True)
            labels = labels.to(device, non_blocking=True)
            embeddings = model(tensors)
            if miner is not None:
                hard_pairs = miner(embeddings, labels)
                loss = loss_fn(embeddings, labels, hard_pairs)
            else:
                loss = loss_fn(embeddings, labels)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            running += loss.item()
            n_batches += 1
        scheduler.step()
        avg_loss = running / max(n_batches, 1)
        history["loss_per_epoch"].append(avg_loss)
        log_fn(
            f"[{epoch:>3}/{config.epochs}] loss={avg_loss:.4f}  "
            f"lr={scheduler.get_last_lr()[0]:.2e}  {time.perf_counter() - t0:.1f}s"
        )

        if epoch % eval_every == 0 or epoch == config.epochs:
            metrics = evaluate_recall(model, test_loader, device=device)
            metrics["epoch"] = epoch
            history["recall_per_epoch"].append(metrics)
            log_fn(
                f"   eval recall@1={metrics['@1']:.3f}  @3={metrics['@3']:.3f}  "
                f"@5={metrics['@5']:.3f}  @10={metrics['@10']:.3f}  "
                f"(n_queries={metrics['n_queries']})"
            )
            if metrics["@5"] > history["best_recall@5"]:
                history["best_recall@5"] = metrics["@5"]
                history["best_epoch"] = epoch
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    return model, history


# ---------------------------------------------------------------------------
# Eval — recall@K with the same semantics as scripts/measure_recall.py
# ---------------------------------------------------------------------------


def _embed_all(model: MotorEncoder, loader: DataLoader, device: str) -> tuple[np.ndarray, list[str], list[str]]:
    model.eval()
    chunks = []
    all_sids: list[str] = []
    all_mids: list[str] = []
    with torch.no_grad():
        for tensors, _labels, sids, mids in loader:
            tensors = tensors.to(device, non_blocking=True)
            emb = model(tensors).cpu().numpy()
            chunks.append(emb)
            all_sids.extend(sids)
            all_mids.extend(mids)
    return np.concatenate(chunks, axis=0), all_sids, all_mids


def evaluate_recall(
    model: MotorEncoder,
    loader: DataLoader,
    *,
    device: str = "cuda",
    ks: tuple[int, ...] = (1, 3, 5, 10),
) -> dict:
    """Recall@K with same-player-different-match definition.

    Steps:
      1. Embed every segment in the held-out loader.
      2. Mean-pool round embeddings per (steamid, match) -> match embeddings.
      3. For each match embedding belonging to a steamid with >=2 matches in
         the held-out set, find K nearest other match embeddings by cosine;
         hit if any has the same steamid.
    """
    embeds, sids, mids = _embed_all(model, loader, device)
    if len(embeds) == 0:
        return {f"@{k}": 0.0 for k in ks} | {"n_queries": 0}

    # Group by (steamid, match) and mean-pool.
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, (sid, mid) in enumerate(zip(sids, mids)):
        groups[(sid, mid)].append(i)

    pooled = []
    pooled_sid: list[str] = []
    pooled_mid: list[str] = []
    for (sid, mid), idxs in groups.items():
        mean_emb = embeds[idxs].mean(axis=0)
        # Re-normalise after pooling so cosine similarity is well-behaved.
        mean_emb = mean_emb / (np.linalg.norm(mean_emb) + 1e-12)
        pooled.append(mean_emb)
        pooled_sid.append(sid)
        pooled_mid.append(mid)
    pooled_arr = np.asarray(pooled, dtype=np.float32)

    # Filter queries to players with >=2 matches in this split.
    matches_by_player: dict[str, int] = defaultdict(int)
    for sid in pooled_sid:
        matches_by_player[sid] += 1
    eligible = {sid for sid, c in matches_by_player.items() if c >= 2}

    max_k = max(ks)
    hits = {k: 0 for k in ks}
    n_queries = 0
    # Cosine similarity = dot product since rows are L2-normalised.
    sim = pooled_arr @ pooled_arr.T
    np.fill_diagonal(sim, -np.inf)  # exclude self
    for q in range(len(pooled_arr)):
        if pooled_sid[q] not in eligible:
            continue
        n_queries += 1
        top = np.argpartition(-sim[q], max_k)[:max_k]
        # Sort the top-K by similarity (descending) for deterministic K-order.
        top = top[np.argsort(-sim[q][top])]
        for k in ks:
            for i in top[:k]:
                if pooled_sid[i] == pooled_sid[q] and pooled_mid[i] != pooled_mid[q]:
                    hits[k] += 1
                    break

    out = {f"@{k}": (hits[k] / n_queries if n_queries else 0.0) for k in ks}
    out["n_queries"] = n_queries
    return out


def _summary_features(segments: list[Segment], tensor_root: Path, store: TensorStore) -> tuple[np.ndarray, list[str], list[str]]:
    """For each segment build a fixed-length stat vector
    (per-channel mean + std + 90th-percentile of abs). Return (N, 3C) array."""
    vecs, sids, mids = [], [], []
    for seg in segments:
        tensors = store.get(seg.match_id, tensor_root)
        arr = tensors[seg.seg_idx]
        feats = np.concatenate(
            [
                arr.mean(axis=1),
                arr.std(axis=1),
                np.quantile(np.abs(arr), 0.9, axis=1),
            ]
        )
        vecs.append(feats.astype(np.float32))
        sids.append(seg.steamid)
        mids.append(seg.match_id)
    return np.asarray(vecs, dtype=np.float32), sids, mids


def motor_cosine_baseline(
    test_segments: list[Segment],
    *,
    tensor_root: Path,
    train_segments: list[Segment] | None = None,
    ks: tuple[int, ...] = (1, 3, 5, 10),
    store: TensorStore | None = None,
) -> dict:
    """Cosine-similarity recall on the same motor signal WITHOUT training.

    For each segment we summarise its motor channels as a fixed-length stat
    vector (per-channel mean + std + 90th-percentile of abs). Mean-pool per
    (player, match) and apply the same recall@K procedure as the ML eval.
    This is the kill-switch baseline.

    Z-score statistics are computed from `train_segments` if provided
    (leakage-free); otherwise they fall back to the test set itself (the
    leaky-but-quick mode used in early scaffolding — kept only for backward
    compatibility).

    Pass a pre-populated `store` (from scan_tensor_dir_with_store) to
    resolve sha-keyed tensor paths correctly after migration.
    """
    store = store or TensorStore()
    seg_arr, seg_sids, seg_mids = _summary_features(test_segments, tensor_root, store)
    if train_segments:
        train_arr, _, _ = _summary_features(train_segments, tensor_root, store)
        stats_mean = train_arr.mean(axis=0, keepdims=True)
        stats_std = train_arr.std(axis=0, keepdims=True)
    else:
        stats_mean = seg_arr.mean(axis=0, keepdims=True)
        stats_std = seg_arr.std(axis=0, keepdims=True)
    seg_arr = seg_arr - stats_mean
    seg_arr /= np.where(stats_std < 1e-6, 1.0, stats_std)
    # L2-norm per row.
    norms = np.linalg.norm(seg_arr, axis=1, keepdims=True)
    seg_arr = seg_arr / np.where(norms < 1e-6, 1.0, norms)

    # Pool per (player, match).
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, (sid, mid) in enumerate(zip(seg_sids, seg_mids)):
        groups[(sid, mid)].append(i)
    pooled = []
    pooled_sid: list[str] = []
    pooled_mid: list[str] = []
    for (sid, mid), idxs in groups.items():
        v = seg_arr[idxs].mean(axis=0)
        v = v / (np.linalg.norm(v) + 1e-12)
        pooled.append(v)
        pooled_sid.append(sid)
        pooled_mid.append(mid)
    pooled_arr = np.asarray(pooled, dtype=np.float32)
    matches_by_player: dict[str, int] = defaultdict(int)
    for sid in pooled_sid:
        matches_by_player[sid] += 1
    eligible = {sid for sid, c in matches_by_player.items() if c >= 2}
    max_k = max(ks)
    hits = {k: 0 for k in ks}
    n_queries = 0
    sim = pooled_arr @ pooled_arr.T
    np.fill_diagonal(sim, -np.inf)
    for q in range(len(pooled_arr)):
        if pooled_sid[q] not in eligible:
            continue
        n_queries += 1
        top = np.argpartition(-sim[q], max_k)[:max_k]
        top = top[np.argsort(-sim[q][top])]
        for k in ks:
            for i in top[:k]:
                if pooled_sid[i] == pooled_sid[q] and pooled_mid[i] != pooled_mid[q]:
                    hits[k] += 1
                    break
    out = {f"@{k}": (hits[k] / n_queries if n_queries else 0.0) for k in ks}
    out["n_queries"] = n_queries
    return out
