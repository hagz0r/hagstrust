"""Similarity scoring and candidate interpretation."""

from hagstrust.similarity.candidates import (
    account_key_from_vector_payload,
    build_candidate_from_search_result,
)
from hagstrust.similarity.scoring import (
    SimilarityEvidenceConfig,
    build_link_candidate,
    cosine_similarity,
    link_confidence_from_similarity,
)

__all__ = [
    "SimilarityEvidenceConfig",
    "account_key_from_vector_payload",
    "build_candidate_from_search_result",
    "build_link_candidate",
    "cosine_similarity",
    "link_confidence_from_similarity",
]
