"""Independent re-implementation of by_player recall@K — verification only.

DELIBERATELY avoids importing anything from hagstrust.ml.* so that any bug
shared between train.py / dataset.py / audit_motor_encoder.py won't be
shared here too. Reads the precomputed atlas embeddings + steamid/match_id
arrays directly from data/ml/atlas_embeddings.npz and re-derives:

  1. The by_player split (test_fraction=0.2, seed=0) — numpy.random only.
  2. recall@K with same-player-different-match definition — pure numpy.

If this matches the reported 99.3% (within rounding noise), we have an
independent confirmation. If it diverges materially, my eval code has a
bug.

Note: the atlas was built by embedding all segments via the canonical
motor_encoder_by_player.pt and mean-pooling per (steamid, match_id). The
audit-reported 99.3% was computed by the same encoder via a different
code path (audit_motor_encoder.py). Matching numbers across two
independent code paths is the verification.
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "data" / "ml" / "atlas_embeddings.npz"
TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"


def gather_player_match_count() -> dict[str, set[str]]:
    """Walk the raw .npz corpus to count, per steamid, the set of matches
    they appear in. NEVER touches hagstrust.ml.dataset — re-reads the same
    files as scan_tensor_dir would, independently.
    """
    out: dict[str, set[str]] = defaultdict(set)
    for f in sorted(TENSOR_ROOT.glob("*.npz")):
        blob = np.load(f, mmap_mode="r")
        sids = blob["steamids"]
        match_arr = blob["match"]
        match_id = str(match_arr[0])
        for sid in sids:
            out[str(sid)].add(match_id)
    return out


def split_by_player_independent(
    by_player_matches: dict[str, set[str]],
    test_fraction: float,
    seed: int,
    min_matches_for_test: int = 2,
) -> tuple[set[str], set[str]]:
    """Re-implementation of split_by_player from scratch — same logic but
    no shared code with hagstrust.ml.dataset."""
    eligible = sorted(
        sid for sid, ms in by_player_matches.items() if len(ms) >= min_matches_for_test
    )
    rng = np.random.default_rng(seed)
    rng.shuffle(eligible)
    n_test = max(1, int(round(len(eligible) * test_fraction)))
    test_players = set(eligible[:n_test])
    train_players = {sid for sid in by_player_matches if sid not in test_players}
    return train_players, test_players


def restrict_atlas_to(test_players: set[str]):
    """Load atlas, keep only rows belonging to test players, mean-pool is
    already done (atlas points are per (steamid, match_id))."""
    blob = np.load(ATLAS)
    emb = blob["embeddings"].astype(np.float32)
    sids = np.array([str(s) for s in blob["steamids"]])
    mids = np.array([str(m) for m in blob["match_ids"]])
    mask = np.array([s in test_players for s in sids], dtype=bool)
    return emb[mask], sids[mask], mids[mask]


def recall_at_k(
    emb: np.ndarray,
    sids: np.ndarray,
    mids: np.ndarray,
    ks: tuple[int, ...] = (1, 3, 5, 10),
) -> dict:
    """Independent recall@K implementation. Same-player-different-match.

    For each query row:
      - cosine similarity with every other row (excluding self via diagonal)
      - top-K nearest by similarity
      - hit if any top-K has same sid and different mid as the query
    """
    # All atlas rows are already L2-normalised at extraction time. Verify.
    norms = np.linalg.norm(emb, axis=1)
    assert np.all(np.abs(norms - 1.0) < 1e-4), f"atlas rows not unit-norm: {norms.min()=}/{norms.max()=}"

    sim = emb @ emb.T  # cosine since rows are unit-norm
    np.fill_diagonal(sim, -np.inf)

    # Eligible queries — same definition as audit code: only count
    # queries from players with >= 2 (sid, mid) entries in the pool.
    matches_by_player: dict[str, int] = defaultdict(int)
    for s in sids:
        matches_by_player[str(s)] += 1
    eligible = {s for s, c in matches_by_player.items() if c >= 2}

    max_k = max(ks)
    hits = {k: 0 for k in ks}
    n_queries = 0
    n_pool = len(emb)

    for q in range(n_pool):
        qsid = str(sids[q])
        qmid = str(mids[q])
        if qsid not in eligible:
            continue
        n_queries += 1
        # argpartition then sort top-K for determinism
        top = np.argpartition(-sim[q], max_k)[:max_k]
        top = top[np.argsort(-sim[q][top])]
        for k in ks:
            for i in top[:k]:
                if str(sids[i]) == qsid and str(mids[i]) != qmid:
                    hits[k] += 1
                    break

    out = {f"@{k}": (hits[k] / n_queries if n_queries else 0.0) for k in ks}
    out["n_queries"] = n_queries
    out["n_pool"] = n_pool
    return out


def main() -> int:
    print("=== independent recall@K verification ===")
    print(f"atlas: {ATLAS}")
    print(f"tensors: {TENSOR_ROOT}")

    if not ATLAS.exists():
        print("missing atlas_embeddings.npz — run scripts/precompute_embedding_atlas.py")
        return 1

    print("\n[1/3] walking tensor corpus (no hagstrust.ml.* imports)...")
    by_player_matches = gather_player_match_count()
    print(
        f"  {len(by_player_matches)} players, "
        f"{len({m for ms in by_player_matches.values() for m in ms})} unique matches"
    )

    print("\n[2/3] re-implementing split_by_player(test_fraction=0.2, seed=0)...")
    train_players, test_players = split_by_player_independent(
        by_player_matches, test_fraction=0.2, seed=0
    )
    print(f"  train players: {len(train_players)}, test players: {len(test_players)}")

    test_emb, test_sids, test_mids = restrict_atlas_to(test_players)
    print(f"  test atlas rows: {len(test_emb)}")

    print("\n[3/3] computing recall@K from scratch (numpy only)...")
    result = recall_at_k(test_emb, test_sids, test_mids)
    print(
        f"\n  recall@1 = {result['@1']:.4f}  "
        f"@3 = {result['@3']:.4f}  "
        f"@5 = {result['@5']:.4f}  "
        f"@10 = {result['@10']:.4f}  "
        f"(n_queries = {result['n_queries']}, n_pool = {result['n_pool']})"
    )

    # Reported numbers from data/ml/recall_motor_by_player.json + audit.
    # Best epoch recall@5 was 0.993; final epoch 0.991. Either is fine
    # for cross-check — the atlas was built from the SAVED checkpoint
    # (best by recall@5), so we expect to land near 0.993.
    print("\n=== verdict ===")
    print(f"  reported by audit (canonical):       recall@5 = 0.993")
    print(f"  independent re-implementation:       recall@5 = {result['@5']:.4f}")
    diff = abs(result["@5"] - 0.993)
    print(f"  absolute difference:                 {diff:.4f}")
    if diff < 0.01:
        print("  PASS — audit's recall@5 confirmed within 1 pp by independent code.")
    elif diff < 0.05:
        print("  WARN — small disagreement, investigate.")
    else:
        print("  FAIL — large disagreement, likely bug in original eval.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
