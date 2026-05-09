"""Similarity scoring and candidate interpretation."""

from hagstrust.similarity.scoring import (
    SimilarityEvidenceConfig,
    build_link_candidate,
    cosine_similarity,
    link_confidence_from_similarity,
)

__all__ = [
    "SimilarityEvidenceConfig",
    "build_link_candidate",
    "cosine_similarity",
    "link_confidence_from_similarity",
]
