from __future__ import annotations

from typing import Any

from hagstrust.core.features import FingerprintVector
from hagstrust.core.identity import AccountKey, AccountLinkCandidate, LinkEvidence
from hagstrust.similarity.scoring import SimilarityEvidenceConfig
from hagstrust.vector import VectorSearchResult


def account_key_from_vector_payload(payload: dict[str, Any]) -> AccountKey:
    return AccountKey(
        tenant_id=str(payload["tenant_id"]),
        game_key=str(payload["game_key"]),
        platform_key=str(payload["platform_key"]),
        external_user_id=str(payload["external_user_id"]),
    )


def build_candidate_from_search_result(
    source_account: AccountKey,
    source_fingerprint: FingerprintVector,
    result: VectorSearchResult,
    config: SimilarityEvidenceConfig,
) -> AccountLinkCandidate:
    candidate_account = account_key_from_vector_payload(result.payload)
    candidate_sample_count = int(result.payload.get("sample_count") or 0)
    candidate_completeness = float(result.payload.get("completeness_score") or 0.0)

    sample_factor = min(
        min(source_fingerprint.sample_count, candidate_sample_count)
        / max(config.min_sample_count_for_high_confidence, 1),
        1.0,
    )
    completeness_factor = min(
        source_fingerprint.completeness_score,
        candidate_completeness,
    )
    confidence = result.score * sample_factor * completeness_factor
    if source_account.game_key != candidate_account.game_key:
        confidence -= config.cross_game_confidence_penalty
    if source_account.tenant_id != candidate_account.tenant_id:
        confidence -= config.cross_tenant_confidence_penalty
    confidence = max(0.0, min(1.0, confidence))

    evidence = [
        LinkEvidence(
            kind="vector_similarity",
            score=result.score,
            description="Vector search returned this account as a nearest neighbor",
            metadata={"point_id": result.point_id},
        ),
        LinkEvidence(
            kind="sample_count",
            score=sample_factor,
            description="Confidence is weighted by the smaller profile sample size",
            metadata={
                "source_sample_count": source_fingerprint.sample_count,
                "candidate_sample_count": candidate_sample_count,
            },
        ),
        LinkEvidence(
            kind="feature_completeness",
            score=completeness_factor,
            description="Confidence is weighted by available gameplay signal coverage",
        ),
    ]
    if source_account.game_key != candidate_account.game_key:
        evidence.append(
            LinkEvidence(
                kind="cross_game_penalty",
                score=config.cross_game_confidence_penalty,
                description="Cross-game links need stronger evidence than same-game links",
            )
        )
    if source_account.tenant_id != candidate_account.tenant_id:
        evidence.append(
            LinkEvidence(
                kind="cross_tenant_penalty",
                score=config.cross_tenant_confidence_penalty,
                description="Cross-tenant links are only valid inside the opt-in network",
            )
        )

    return AccountLinkCandidate(
        source_account=source_account,
        candidate_account=candidate_account,
        similarity_score=result.score,
        link_confidence=confidence,
        evidence=tuple(evidence),
        model_version=config.model_version,
        metadata={"vector_point_id": result.point_id},
    )
