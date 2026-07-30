"""ML embedding/atlas endpoints.

Surface the trained motor-encoder's representation to the frontend:
  * `/v1/ml/atlas` — precomputed UMAP-2D layout of every (player, match)
  * `/v1/ml/neighbors` — top-K nearest (player, match) by cosine
  * `/v1/ml/audit` — interactive recall@K under custom channel/magnitude
  * `/v1/ml/identify-round` — predict identity for a single round

All endpoints read from the precomputed atlas + the canonical
checkpoint. The atlas is loaded once at first request (lazy import to
avoid pulling torch into every API boot).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[4]
ATLAS_JSON = ROOT / "data" / "ml" / "atlas.json"
ATLAS_EMBEDDINGS = ROOT / "data" / "ml" / "atlas_embeddings.npz"
NICKNAMES_JSON = ROOT / "data" / "ml" / "player_nicknames.json"

# match_id format: "<teamA>-vs-<teamB>-m<N>-<map>[-pK]"
_MATCHUP_RE = re.compile(r"^(?P<matchup>[a-z0-9-]+?-vs-[a-z0-9-]+?)-m\d+-")
_MAP_RE = re.compile(r"-m\d+-(?P<map>[a-z0-9]+)(?:-p\d+)?$")


def _matchup_of(match_id: str) -> str | None:
    m = _MATCHUP_RE.match(match_id)
    return m.group("matchup") if m else None


def _map_of(match_id: str) -> str | None:
    m = _MAP_RE.search(match_id)
    return m.group("map") if m else None

router = APIRouter(prefix="/v1/ml", tags=["ml"])


# ---------------------------------------------------------------------------
# Atlas cache — load once, serve many times.
# ---------------------------------------------------------------------------


class _AtlasCache:
    """Lazy holder for the atlas JSON + the matching 128-d embedding matrix."""

    def __init__(self) -> None:
        self._atlas: dict[str, Any] | None = None
        self._embeddings: np.ndarray | None = None
        self._steamids: np.ndarray | None = None
        self._match_ids: np.ndarray | None = None
        self._nicknames: dict[str, dict[str, Any]] | None = None

    def _load_nicknames(self) -> dict[str, dict[str, Any]]:
        if self._nicknames is None:
            if NICKNAMES_JSON.exists():
                try:
                    self._nicknames = json.loads(
                        NICKNAMES_JSON.read_text(encoding="utf-8")
                    )
                except Exception:
                    self._nicknames = {}
            else:
                self._nicknames = {}
        return self._nicknames

    def get_atlas(self) -> dict[str, Any]:
        if self._atlas is None:
            if not ATLAS_JSON.exists():
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Embedding atlas not built. Run "
                        "`python scripts/precompute_embedding_atlas.py` first."
                    ),
                )
            atlas = json.loads(ATLAS_JSON.read_text(encoding="utf-8"))
            nicknames = self._load_nicknames()
            # Enrich each point with nickname + matchup + map.
            for p in atlas.get("points", []):
                meta = nicknames.get(p["steamid"])
                p["nickname"] = meta["name"] if meta else None
                p["matchup"] = _matchup_of(p["match_id"])
                p["map"] = _map_of(p["match_id"])
            atlas["has_nicknames"] = bool(nicknames)
            atlas["maps"] = sorted(
                {p["map"] for p in atlas.get("points", []) if p.get("map")}
            )
            atlas["matchups"] = sorted(
                {p["matchup"] for p in atlas.get("points", []) if p.get("matchup")}
            )
            self._atlas = atlas
        return self._atlas

    def get_embeddings(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if self._embeddings is None:
            if not ATLAS_EMBEDDINGS.exists():
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Atlas embeddings npz missing. Rerun "
                        "`python scripts/precompute_embedding_atlas.py`."
                    ),
                )
            blob = np.load(ATLAS_EMBEDDINGS)
            self._embeddings = blob["embeddings"].astype(np.float32)
            self._steamids = blob["steamids"]
            self._match_ids = blob["match_ids"]
        return self._embeddings, self._steamids, self._match_ids


_cache = _AtlasCache()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/atlas")
def get_atlas() -> dict[str, Any]:
    """Return the full precomputed 2-D UMAP layout for the frontend."""
    return _cache.get_atlas()


@router.get("/neighbors")
def get_neighbors(
    steamid: str = Query(..., description="steamid of the query player"),
    match_id: str = Query(..., description="match_id (basename of .dem) the player was in"),
    k: int = Query(10, ge=1, le=50, description="number of nearest neighbours to return"),
) -> dict[str, Any]:
    """Top-K nearest (player, match) points by cosine, with hit/miss flag.

    A neighbour is a `hit` when it shares the query's steamid and was a
    different match — same definition as recall@K.
    """
    embeddings, steamids, match_ids = _cache.get_embeddings()
    rows = np.where((steamids == steamid) & (match_ids == match_id))[0]
    if len(rows) == 0:
        raise HTTPException(
            status_code=404,
            detail=f"no atlas entry for steamid={steamid} match_id={match_id}",
        )
    q_idx = int(rows[0])
    q = embeddings[q_idx]
    sim = embeddings @ q  # vectors already L2-normalised
    sim[q_idx] = -np.inf  # exclude self

    nicknames = _cache._load_nicknames()

    top_idx = np.argpartition(-sim, k)[:k]
    top_idx = top_idx[np.argsort(-sim[top_idx])]
    neighbours = []
    for i in top_idx:
        sid_i = str(steamids[i])
        mid_i = str(match_ids[i])
        is_hit = bool(sid_i == steamid and mid_i != match_id)
        nick_meta = nicknames.get(sid_i)
        neighbours.append(
            {
                "steamid": sid_i,
                "match_id": mid_i,
                "similarity": float(sim[i]),
                "is_hit": is_hit,
                "nickname": nick_meta["name"] if nick_meta else None,
                "matchup": _matchup_of(mid_i),
                "map": _map_of(mid_i),
            }
        )

    # Same-player ceiling: how many other matches of this player exist
    # in the atlas (the upper bound recall@K could ever hit).
    same_player_mask = (steamids == steamid)
    same_player_total = int(same_player_mask.sum() - 1)  # minus self

    # Cluster cohesion: avg cosine between the query and the player's
    # OTHER atlas entries (intra-player), vs avg cosine to NEAREST K
    # entries belonging to OTHER players (nearest-other). A big gap
    # means the player's cluster is well-separated from the rest.
    intra_idx = np.where(same_player_mask)[0]
    intra_idx = intra_idx[intra_idx != q_idx]
    intra_cos = float(sim[intra_idx].mean()) if intra_idx.size else None

    other_mask = ~same_player_mask
    other_sims = np.where(other_mask, sim, -np.inf)
    # avg of top-K cosines to other-player entries
    k_other = min(k, int(other_mask.sum()))
    other_top = np.argpartition(-other_sims, k_other)[:k_other] if k_other else np.array([], dtype=int)
    nearest_other_cos = float(other_sims[other_top].mean()) if other_top.size else None

    query_nick = nicknames.get(steamid)
    return {
        "query": {
            "steamid": steamid,
            "match_id": match_id,
            "nickname": query_nick["name"] if query_nick else None,
            "matchup": _matchup_of(match_id),
            "map": _map_of(match_id),
        },
        "k": k,
        "same_player_in_atlas": same_player_total,
        "neighbors": neighbours,
        "cluster": {
            "intra_player_avg_cosine": intra_cos,
            "nearest_other_avg_cosine": nearest_other_cos,
            "separation": (
                None
                if intra_cos is None or nearest_other_cos is None
                else float(intra_cos - nearest_other_cos)
            ),
            "n_same_player_used": int(intra_idx.size),
        },
    }


@router.get("/players")
def list_players() -> dict[str, Any]:
    """Distinct players present in the atlas, with nicknames + match counts.

    Used by the frontend to drive search / filter chips so the user never
    has to type a steamid."""
    _, steamids, _ = _cache.get_embeddings()
    nicknames = _cache._load_nicknames()
    by_sid: dict[str, int] = {}
    for sid in steamids:
        sid_str = str(sid)
        by_sid[sid_str] = by_sid.get(sid_str, 0) + 1
    players = []
    for sid, count in by_sid.items():
        meta = nicknames.get(sid)
        players.append(
            {
                "steamid": sid,
                "nickname": meta["name"] if meta else None,
                "aliases": meta["aliases"] if meta else None,
                "n_matches": count,
            }
        )
    # Players with nicknames first (alphabetical), then unnamed.
    players.sort(
        key=lambda p: (
            p["nickname"] is None,
            (p["nickname"] or p["steamid"]).lower(),
        )
    )
    return {"players": players, "count": len(players)}


# ---------------------------------------------------------------------------
# /v1/ml/audit — interactive recall@K under custom channel ablation.
# ---------------------------------------------------------------------------


CHANNEL_NAMES = ("d_yaw", "d_pitch", "d2_yaw", "d2_pitch", "speed", "v_z", "firing")


class AuditRequest(BaseModel):
    channels_keep: list[int] = Field(
        default_factory=lambda: list(range(7)),
        description="Channel indices (0..6) to keep — others are zeroed before the forward pass.",
    )
    magnitude_removed: bool = Field(
        default=False,
        description="If true, per-(segment, channel) unit-variance normalisation strips the absolute scale.",
    )
    ks: list[int] = Field(default_factory=lambda: [1, 3, 5, 10])


@router.get("/audit/info")
def audit_info() -> dict[str, Any]:
    """Static metadata the frontend needs to render the playground."""
    return {
        "channel_names": list(CHANNEL_NAMES),
        "canonical_recall_at_5": 0.993,  # the published headline number
        "split": "by_player (test_fraction=0.2, seed=0)",
    }


@router.post("/audit")
def run_audit(req: AuditRequest) -> dict[str, Any]:
    """Run recall@K on the held-out test set with the requested ablation.

    First call after server start pays a ~25s lazy-load cost; subsequent
    calls are sub-second (cached forward pass per ablation configuration).
    """
    from hagstrust.ml.audit_service import get_audit_service

    service = get_audit_service()
    try:
        return service.audit(
            channels_keep=req.channels_keep,
            magnitude_removed=req.magnitude_removed,
            ks=tuple(req.ks),
        )
    except RuntimeError as err:
        raise HTTPException(status_code=503, detail=str(err)) from err


# ---------------------------------------------------------------------------
# /v1/ml/identify — per-round single-segment player identification.
# ---------------------------------------------------------------------------


@router.get("/identify/matches")
def list_identifiable_matches() -> dict[str, Any]:
    """Every match available for the round identifier (i.e. has tensors)."""
    from hagstrust.ml.audit_service import get_audit_service

    try:
        matches = get_audit_service().list_matches()
    except RuntimeError as err:
        raise HTTPException(status_code=503, detail=str(err)) from err
    return {"matches": matches, "count": len(matches)}


@router.get("/identify/{match_id}")
def identify_match(
    match_id: str,
    k: int = Query(3, ge=1, le=10),
) -> dict[str, Any]:
    """For every (player, round) in the match, predict the player identity
    via single-round embedding → nearest atlas pool entry. Atlas entries
    from the same match are excluded so a player can't trivially match
    themselves.
    """
    from hagstrust.ml.audit_service import get_audit_service

    try:
        return get_audit_service().identify_match(match_id, k=k)
    except RuntimeError as err:
        raise HTTPException(status_code=503, detail=str(err)) from err
