from __future__ import annotations

import math
from dataclasses import dataclass

from hagstrust.core.features import FingerprintVector
from hagstrust.core.identity import AccountKey, AccountLinkCandidate, LinkEvidence


@dataclass(frozen=True, slots=True)
class SimilarityEvidenceConfig:
    model_version: str
    min_sample_count_for_high_confidence: int = 10
    cross_game_confidence_penalty: float = 0.15
    cross_tenant_confidence_penalty: float = 0.05


def cosine_similarity(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    if len(left) != len(right):
        raise ValueError("vectors must have equal length")
    if not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (left_norm * right_norm)))


def link_confidence_from_similarity(
    similarity_score: float,
    source: FingerprintVector,
    candidate: FingerprintVector,
    config: SimilarityEvidenceConfig,
) -> float:
    sample_count = min(source.sample_count, candidate.sample_count)
    sample_factor = min(
        sample_count / max(config.min_sample_count_for_high_confidence, 1),
        1.0,
    )
    completeness_factor = min(source.completeness_score, candidate.completeness_score)
    confidence = similarity_score * sample_factor * completeness_factor
    if source.game_key != candidate.game_key:
        confidence -= config.cross_game_confidence_penalty
    if source.tenant_id != candidate.tenant_id:
        confidence -= config.cross_tenant_confidence_penalty
    return max(0.0, min(1.0, confidence))


def build_link_candidate(
    source_account: AccountKey,
    candidate_account: AccountKey,
    source_fingerprint: FingerprintVector,
    candidate_fingerprint: FingerprintVector,
    config: SimilarityEvidenceConfig,
) -> AccountLinkCandidate:
    similarity_score = cosine_similarity(
        source_fingerprint.vector,
        candidate_fingerprint.vector,
    )
    confidence = link_confidence_from_similarity(
        similarity_score,
        source_fingerprint,
        candidate_fingerprint,
        config,
    )
    evidence = [
        LinkEvidence(
            kind="vector_similarity",
            score=similarity_score,
            description="Behavioral fingerprint vectors are close in cosine space",
            metadata={
                "feature_version": source_fingerprint.feature_version,
                "candidate_feature_version": candidate_fingerprint.feature_version,
            },
        ),
        LinkEvidence(
            kind="sample_count",
            score=min(
                min(source_fingerprint.sample_count, candidate_fingerprint.sample_count)
                / max(config.min_sample_count_for_high_confidence, 1),
                1.0,
            ),
            description="Confidence is weighted by the smaller profile sample size",
            metadata={
                "source_sample_count": source_fingerprint.sample_count,
                "candidate_sample_count": candidate_fingerprint.sample_count,
            },
        ),
        LinkEvidence(
            kind="feature_completeness",
            score=min(
                source_fingerprint.completeness_score,
                candidate_fingerprint.completeness_score,
            ),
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
        similarity_score=similarity_score,
        link_confidence=confidence,
        evidence=tuple(evidence),
        model_version=config.model_version,
    )
