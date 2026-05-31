"""Interactive audit eval service for the /v1/ml/audit endpoint.

Loads the canonical motor encoder + held-out test tensors once, then
re-evaluates recall@K under arbitrary channel-keep masks and an optional
magnitude-removal step. Result of each (channels, magnitude_removed)
combination is cached.

Held-out is the by_player split with seed=0 / test_fraction=0.2 — same
as the canonical reported number (recall@5 = 99.3%). Keeps the comparison
apples-to-apples for whatever the user toggles in the frontend.
"""
from __future__ import annotations

import threading
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"
CHECKPOINT = ROOT / "data" / "ml" / "checkpoints" / "motor_encoder_by_player.pt"

CHANNEL_NAMES = ("d_yaw", "d_pitch", "d2_yaw", "d2_pitch", "speed", "v_z", "firing")


class AuditService:
    """Singleton wrapper around the canonical encoder + test set.

    All torch/model loading is lazy: the first audit call pays a one-time
    ~25s setup, every subsequent call hits warm caches.
    """

    def __init__(self) -> None:
        self._loaded = False
        self._lock = threading.Lock()
        # Populated on first _ensure_loaded() call.
        self._model = None  # type: ignore[assignment]
        self._device = "cpu"
        self._tensors: np.ndarray | None = None  # (N, 7, L) z-scored once
        self._sids: list[str] = []
        self._mids: list[str] = []
        # Train stats — needed to z-score arbitrary matches for identify().
        self._mean: np.ndarray | None = None
        self._std: np.ndarray | None = None
        # Atlas pool embeddings — lazy-loaded the first time identify() runs.
        self._atlas_emb: np.ndarray | None = None
        self._atlas_sids: np.ndarray | None = None
        self._atlas_mids: np.ndarray | None = None
        # Cache: (channels_keep_tuple, magnitude_removed) -> recall dict
        self._cache: dict[tuple, dict[str, Any]] = {}

    # -------------------------------------------------------- private helpers

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            self._load()
            self._loaded = True

    def _load(self) -> None:
        import torch  # lazy — keeps the API process startup torch-free

        from hagstrust.ml.dataset import (
            MotorSegmentDataset,
            TensorStore,
            build_label_map,
            compute_channel_stats,
            scan_tensor_dir_with_store,
            split_by_player,
        )
        from hagstrust.ml.encoder import MotorEncoder
        from hagstrust.ml.train import _collate
        from torch.utils.data import DataLoader

        if not CHECKPOINT.exists():
            raise RuntimeError(
                f"motor encoder checkpoint missing: {CHECKPOINT}. "
                "Run scripts/train_motor_encoder.py first."
            )

        _has_tensors = (
            TENSOR_ROOT.exists()
            and (
                any(TENSOR_ROOT.glob("*.npz"))
                or any(TENSOR_ROOT.glob("v*/*.npz"))
            )
        )
        if not _has_tensors:
            raise RuntimeError(
                f"no tensors under {TENSOR_ROOT}. "
                "Run scripts/extract_motor_tensors.py first."
            )

        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        ckpt = torch.load(CHECKPOINT, map_location=self._device, weights_only=False)
        cfg = ckpt["config"]

        segments, store = scan_tensor_dir_with_store(TENSOR_ROOT)
        train, test = split_by_player(segments, test_fraction=0.2, seed=0)
        mean, std = compute_channel_stats(train, tensor_root=TENSOR_ROOT, store=store)
        self._mean = mean
        self._std = std
        label_map = build_label_map(train)

        ds = MotorSegmentDataset(
            test,
            tensor_root=TENSOR_ROOT,
            label_to_id=label_map,
            mean=mean,
            std=std,
            store=store,
        )
        loader = DataLoader(ds, batch_size=256, shuffle=False, collate_fn=_collate)

        self._model = MotorEncoder(
            in_channels=7, embed_dim=cfg.get("embed_dim", 128)
        ).to(self._device)
        self._model.load_state_dict(ckpt["state_dict"])
        self._model.eval()

        # Cache the (already z-scored) tensors in CPU memory so we can
        # bypass the dataset on each audit call. ~10k * 7 * 1024 * 4B ≈ 280 MB.
        chunks: list[np.ndarray] = []
        for tensors, _labels, s, m in loader:
            chunks.append(tensors.numpy().astype(np.float32))
            self._sids.extend(s)
            self._mids.extend(m)
        self._tensors = np.concatenate(chunks, axis=0)

    # -------------------------------------------------------- public API

    def is_ready(self) -> bool:
        return self._loaded

    def warmup(self) -> dict[str, Any]:
        """Force the lazy load and report what's available."""
        self._ensure_loaded()
        return {
            "loaded": True,
            "device": self._device,
            "n_test_segments": int(self._tensors.shape[0]) if self._tensors is not None else 0,
            "n_test_pool_entries": len(set(zip(self._sids, self._mids))),
            "channel_names": list(CHANNEL_NAMES),
        }

    def audit(
        self,
        channels_keep: list[int],
        magnitude_removed: bool,
        ks: tuple[int, ...] = (1, 3, 5, 10),
    ) -> dict[str, Any]:
        """Evaluate recall@K on the canonical test set under custom ablation.

        channels_keep: list of channel indices (0..6) to keep — every other
            channel will be set to zero before the forward pass.
        magnitude_removed: if true, divide each (segment, channel) by its
            own std along the time axis (strips absolute scale).
        """
        self._ensure_loaded()
        assert self._tensors is not None and self._model is not None
        keep = tuple(sorted({c for c in channels_keep if 0 <= c <= 6}))
        cache_key = (keep, bool(magnitude_removed), ks)
        if cache_key in self._cache:
            return self._cache[cache_key]

        import torch

        # Build masked tensor.
        zero_set = {c for c in range(7) if c not in keep}
        x = torch.from_numpy(self._tensors)
        if zero_set:
            x = x.clone()
            for c in zero_set:
                x[:, c, :] = 0.0
        if magnitude_removed:
            x = x.clone() if not zero_set else x
            std_per = x.std(dim=2, keepdim=True)
            x = x / std_per.clamp_min(1e-3)
        x = x.to(self._device)

        # Forward in chunks to keep VRAM contained.
        chunk = 256
        embeds_chunks: list[np.ndarray] = []
        with torch.no_grad():
            for i in range(0, x.shape[0], chunk):
                emb = self._model(x[i : i + chunk]).cpu().numpy()
                embeds_chunks.append(emb)
        embeds = np.concatenate(embeds_chunks, axis=0)

        # Mean-pool per (sid, mid) → cosine recall.
        groups: dict[tuple[str, str], list[int]] = defaultdict(list)
        for i, (s, m) in enumerate(zip(self._sids, self._mids)):
            groups[(s, m)].append(i)
        pooled = np.zeros((len(groups), embeds.shape[1]), dtype=np.float32)
        p_sid: list[str] = []
        p_mid: list[str] = []
        for row, ((sid, mid), idxs) in enumerate(sorted(groups.items())):
            v = embeds[idxs].mean(axis=0)
            v /= np.linalg.norm(v) + 1e-12
            pooled[row] = v
            p_sid.append(sid)
            p_mid.append(mid)

        matches_by_player: dict[str, int] = defaultdict(int)
        for sid in p_sid:
            matches_by_player[sid] += 1
        eligible = {sid for sid, n in matches_by_player.items() if n >= 2}

        max_k = max(ks)
        sim = pooled @ pooled.T
        np.fill_diagonal(sim, -np.inf)
        hits = {k: 0 for k in ks}
        n_queries = 0
        for q in range(len(pooled)):
            if p_sid[q] not in eligible:
                continue
            n_queries += 1
            top = np.argpartition(-sim[q], max_k)[:max_k]
            top = top[np.argsort(-sim[q][top])]
            for k in ks:
                for i in top[:k]:
                    if p_sid[i] == p_sid[q] and p_mid[i] != p_mid[q]:
                        hits[k] += 1
                        break

        result: dict[str, Any] = {
            "channels_kept": [CHANNEL_NAMES[c] for c in keep],
            "channels_zeroed": [CHANNEL_NAMES[c] for c in sorted(zero_set)],
            "magnitude_removed": bool(magnitude_removed),
            "n_queries": int(n_queries),
            "n_pool_entries": int(len(pooled)),
            "recall": {f"@{k}": float(hits[k] / n_queries if n_queries else 0.0) for k in ks},
        }
        self._cache[cache_key] = result
        return result


    # -------------------------------------------------------- identify

    def _ensure_atlas_loaded(self) -> None:
        if self._atlas_emb is not None:
            return
        atlas_path = ROOT / "data" / "ml" / "atlas_embeddings.npz"
        if not atlas_path.exists():
            raise RuntimeError(
                f"atlas embeddings npz missing: {atlas_path}. "
                "Run scripts/precompute_embedding_atlas.py first."
            )
        blob = np.load(atlas_path)
        self._atlas_emb = blob["embeddings"].astype(np.float32)
        self._atlas_sids = blob["steamids"]
        self._atlas_mids = blob["match_ids"]

    def identify_match(self, match_id: str, k: int = 3) -> dict[str, Any]:
        """For every round-segment of `match_id`, identify the player from the
        atlas pool. Returns one entry per (steamid, round) with the true
        steamid, the top-K nearest atlas entries (excluding any from this
        match), and a hit flag.
        """
        self._ensure_loaded()
        self._ensure_atlas_loaded()
        assert self._model is not None
        assert self._atlas_emb is not None
        assert self._atlas_sids is not None
        assert self._atlas_mids is not None
        assert self._mean is not None and self._std is not None

        import torch

        from hagstrust.ml.dataset import scan_tensor_dir_with_store as _scan

        _segs, _store = _scan(TENSOR_ROOT)
        npz_path = _store.path_map.get(match_id) or (TENSOR_ROOT / f"{match_id}.npz")
        if not npz_path.exists():
            raise RuntimeError(f"unknown match: {match_id}")
        blob = np.load(npz_path)
        raw = blob["tensors"].astype(np.float32)  # (N, 7, L)
        sids = [str(s) for s in blob["steamids"]]
        rounds = [int(r) for r in blob["rounds"]]

        # z-score with the same train stats the encoder saw.
        normed = (raw - self._mean[None, :, None]) / self._std[None, :, None]
        x = torch.from_numpy(normed).to(self._device)

        # Forward in chunks.
        chunk = 256
        embeds_chunks: list[np.ndarray] = []
        with torch.no_grad():
            for i in range(0, x.shape[0], chunk):
                emb = self._model(x[i : i + chunk]).cpu().numpy()
                embeds_chunks.append(emb)
        query = np.concatenate(embeds_chunks, axis=0)  # (N, 128)

        # Cosine vs atlas — exclude any atlas entry from this same match_id.
        same_match_mask = self._atlas_mids == match_id
        sim = query @ self._atlas_emb.T  # (N_query, N_atlas)
        sim[:, same_match_mask] = -np.inf  # block predictions from the same match
        top_idx = np.argpartition(-sim, k, axis=1)[:, :k]

        results: list[dict[str, Any]] = []
        for i in range(len(query)):
            row = top_idx[i]
            row = row[np.argsort(-sim[i][row])]
            preds: list[dict[str, Any]] = []
            for j in row:
                pred_sid = str(self._atlas_sids[j])
                preds.append(
                    {
                        "steamid": pred_sid,
                        "match_id": str(self._atlas_mids[j]),
                        "similarity": float(sim[i][j]),
                        "is_hit": pred_sid == sids[i],
                    }
                )
            results.append(
                {
                    "steamid": sids[i],
                    "round_num": rounds[i],
                    "top1_hit": preds[0]["is_hit"] if preds else False,
                    "predictions": preds,
                }
            )

        # Aggregate stats — per-player and overall accuracy.
        by_player: dict[str, list[bool]] = {}
        for r in results:
            by_player.setdefault(r["steamid"], []).append(r["top1_hit"])
        player_summary = sorted(
            (
                {
                    "steamid": sid,
                    "n_rounds": len(hits),
                    "top1_correct": int(sum(hits)),
                    "accuracy": (sum(hits) / len(hits)) if hits else 0.0,
                }
                for sid, hits in by_player.items()
            ),
            key=lambda d: -d["accuracy"],
        )
        return {
            "match_id": match_id,
            "k": k,
            "n_rounds": len(results),
            "n_players": len(by_player),
            "overall_top1_accuracy": (
                sum(r["top1_hit"] for r in results) / len(results) if results else 0.0
            ),
            "per_player": player_summary,
            "rounds": results,
        }

    def list_matches(self) -> list[dict[str, Any]]:
        """List every match available in the tensor corpus (from atlas pool)."""
        self._ensure_atlas_loaded()
        assert self._atlas_mids is not None and self._atlas_sids is not None
        from collections import Counter

        # Match-level metadata: # of distinct players + # of pool entries.
        counts: Counter[str] = Counter(str(m) for m in self._atlas_mids)
        return [
            {"match_id": mid, "n_players": count}
            for mid, count in sorted(counts.items())
        ]


_service: AuditService | None = None


def get_audit_service() -> AuditService:
    global _service
    if _service is None:
        _service = AuditService()
    return _service
