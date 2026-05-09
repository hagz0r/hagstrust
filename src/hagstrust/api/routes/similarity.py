"""Similarity search endpoint: find players similar to a given (account, match)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hagstrust.api.dependencies import get_qdrant, get_session
from hagstrust.api.schemas import (
    SimilarityCandidate,
    SimilaritySearchRequest,
    SimilaritySearchResponse,
)
from hagstrust.jobs.keys import (
    aggregated_collection_name,
    per_match_collection_name,
    per_match_point_id,
)
from hagstrust.similarity.scoring import SimilarityEvidenceConfig
from hagstrust.storage.db.models import Account, Fingerprint, Match
from hagstrust.storage.db.repositories import get_tenant_id_by_slug
from hagstrust.vector.qdrant import QdrantVectorIndex

router = APIRouter(prefix="/v1/similarity", tags=["similarity"])

DEFAULT_TENANT_SLUG = "local"


def _game_key_from_feature_version(feature_version: str) -> str:
    if feature_version.startswith("universal"):
        return "universal"
    if feature_version.startswith("cs2"):
        return "cs2"
    raise HTTPException(
        status_code=400,
        detail=f"unsupported feature_version: {feature_version!r}",
    )


def _qdrant_retrieve_with_vector(
    qdrant: QdrantVectorIndex,
    collection_name: str,
    point_id: str,
) -> tuple[tuple[float, ...], dict[str, Any]] | None:
    client = qdrant._get_client()  # noqa: SLF001 — internal client access for retrieve
    points = client.retrieve(
        collection_name=collection_name,
        ids=[point_id],
        with_vectors=True,
        with_payload=True,
    )
    if not points:
        return None
    point = points[0]
    vector = tuple(float(v) for v in (point.vector or []))
    payload = dict(point.payload or {})
    return vector, payload


@router.post("/search", response_model=SimilaritySearchResponse)
async def search_similar(
    request: SimilaritySearchRequest,
    qdrant: QdrantVectorIndex = Depends(get_qdrant),
    session: AsyncSession = Depends(get_session),
) -> SimilaritySearchResponse:
    tenant_id = await get_tenant_id_by_slug(session, DEFAULT_TENANT_SLUG)
    game_key = _game_key_from_feature_version(request.feature_version)

    if request.scope == "per_match":
        if request.match_id is None:
            raise HTTPException(
                status_code=400,
                detail="match_id is required when scope=per_match",
            )
        collection = per_match_collection_name(game_key, request.feature_version)
        source_point_id = per_match_point_id(
            str(request.account_id), str(request.match_id), request.feature_version
        )
    else:
        collection = aggregated_collection_name(game_key, request.feature_version)
        fp_row = (
            await session.execute(
                select(Fingerprint)
                .where(Fingerprint.account_id == request.account_id)
                .where(Fingerprint.feature_version == request.feature_version)
                .where(Fingerprint.game_key == game_key)
            )
        ).scalar_one_or_none()
        if fp_row is None:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"no aggregated fingerprint for account_id={request.account_id} "
                    f"feature_version={request.feature_version!r}"
                ),
            )
        source_point_id = fp_row.qdrant_point_id

    retrieved = _qdrant_retrieve_with_vector(qdrant, collection, source_point_id)
    if retrieved is None:
        raise HTTPException(
            status_code=404,
            detail=f"source vector not found in collection {collection}",
        )
    source_vector, source_payload = retrieved
    source_external_user_id = str(source_payload.get("external_user_id", ""))
    source_sample_count = int(source_payload.get("sample_count") or 0)
    source_completeness = float(source_payload.get("completeness_score") or 0.0)

    # Pull a few extra hits so we can drop the source itself before slicing top_n.
    raw_results = qdrant.search(
        collection_name=collection,
        query_vector=source_vector,
        limit=request.top_n + 1,
    )
    raw_results = [r for r in raw_results if r.point_id != source_point_id][: request.top_n]

    candidate_account_ids = {
        uuid.UUID(str(r.payload.get("account_id")))
        for r in raw_results
        if r.payload.get("account_id")
    }
    candidate_match_ids = {
        uuid.UUID(str(r.payload.get("match_id")))
        for r in raw_results
        if r.payload.get("match_id")
    }

    accounts_by_id: dict[uuid.UUID, Account] = {}
    if candidate_account_ids:
        rows = (
            await session.execute(
                select(Account).where(Account.id.in_(candidate_account_ids))
            )
        ).scalars().all()
        accounts_by_id = {row.id: row for row in rows}

    matches_by_id: dict[uuid.UUID, Match] = {}
    if candidate_match_ids:
        rows = (
            await session.execute(
                select(Match).where(Match.id.in_(candidate_match_ids))
            )
        ).scalars().all()
        matches_by_id = {row.id: row for row in rows}

    config = SimilarityEvidenceConfig(model_version="hagstrust.api.v1")

    candidates: list[SimilarityCandidate] = []
    for raw in raw_results:
        cand_account_id_raw = raw.payload.get("account_id")
        cand_match_id_raw = raw.payload.get("match_id")
        cand_account_id = (
            uuid.UUID(str(cand_account_id_raw)) if cand_account_id_raw else None
        )
        cand_match_id = (
            uuid.UUID(str(cand_match_id_raw)) if cand_match_id_raw else None
        )
        cand_external_user_id = str(raw.payload.get("external_user_id", ""))
        cand_sample_count = int(raw.payload.get("sample_count") or 0)
        cand_completeness = float(raw.payload.get("completeness_score") or 0.0)

        similarity = max(0.0, min(1.0, float(raw.score)))
        sample_factor = min(
            min(source_sample_count, cand_sample_count)
            / max(config.min_sample_count_for_high_confidence, 1),
            1.0,
        )
        completeness_factor = min(source_completeness, cand_completeness)
        confidence = max(
            0.0,
            min(1.0, similarity * sample_factor * completeness_factor),
        )

        match_row = matches_by_id.get(cand_match_id) if cand_match_id else None
        account_row = accounts_by_id.get(cand_account_id) if cand_account_id else None

        candidates.append(
            SimilarityCandidate(
                account_id=cand_account_id or uuid.uuid4(),
                external_user_id=cand_external_user_id,
                canonical_name=account_row.canonical_name if account_row else None,
                match_id=cand_match_id,
                external_match_id=match_row.external_match_id if match_row else None,
                map_name=match_row.map_name if match_row else None,
                similarity=similarity,
                confidence=confidence,
                sample_count=cand_sample_count,
                completeness_score=cand_completeness,
                same_player=cand_external_user_id == source_external_user_id,
            )
        )

    return SimilaritySearchResponse(
        source_account_id=request.account_id,
        source_external_user_id=source_external_user_id,
        source_match_id=request.match_id,
        feature_version=request.feature_version,
        scope=request.scope,
        candidates=candidates,
    )
