from __future__ import annotations

import unittest

from hagstrust.core.features import FingerprintVector
from hagstrust.core.identity import AccountKey
from hagstrust.similarity import (
    SimilarityEvidenceConfig,
    build_link_candidate,
    cosine_similarity,
)


def fingerprint(
    tenant_id: str,
    game_key: str,
    external_user_id: str,
    vector: tuple[float, ...],
    sample_count: int = 10,
    completeness_score: float = 1.0,
) -> FingerprintVector:
    return FingerprintVector(
        tenant_id=tenant_id,
        game_key=game_key,
        platform_key=tenant_id,
        external_user_id=external_user_id,
        feature_version="test:v1",
        vector=vector,
        sample_count=sample_count,
        completeness_score=completeness_score,
    )


def account(tenant_id: str, game_key: str, external_user_id: str) -> AccountKey:
    return AccountKey(
        tenant_id=tenant_id,
        game_key=game_key,
        platform_key=tenant_id,
        external_user_id=external_user_id,
    )


class SimilarityScoringTests(unittest.TestCase):
    def test_cosine_similarity_bounds(self) -> None:
        self.assertEqual(cosine_similarity((1.0, 0.0), (1.0, 0.0)), 1.0)
        self.assertEqual(cosine_similarity((1.0, 0.0), (0.0, 1.0)), 0.0)

    def test_candidate_confidence_uses_sample_and_completeness(self) -> None:
        source = fingerprint("faceit", "cs2", "player1", (1.0, 0.0), sample_count=10)
        candidate = fingerprint(
            "faceit",
            "cs2",
            "player2",
            (1.0, 0.0),
            sample_count=5,
            completeness_score=0.8,
        )

        result = build_link_candidate(
            account("faceit", "cs2", "player1"),
            account("faceit", "cs2", "player2"),
            source,
            candidate,
            SimilarityEvidenceConfig(model_version="test"),
        )

        self.assertEqual(result.similarity_score, 1.0)
        self.assertEqual(result.link_confidence, 0.4)
        self.assertFalse(result.is_cross_game())

    def test_cross_game_candidate_gets_penalty_and_evidence(self) -> None:
        source = fingerprint("faceit", "cs2", "player1", (1.0, 0.0))
        candidate = fingerprint("riot", "valorant", "player2", (1.0, 0.0))

        result = build_link_candidate(
            account("faceit", "cs2", "player1"),
            account("riot", "valorant", "player2"),
            source,
            candidate,
            SimilarityEvidenceConfig(model_version="test"),
        )

        self.assertTrue(result.is_cross_game())
        self.assertTrue(result.is_cross_tenant())
        self.assertLess(result.link_confidence, result.similarity_score)
        self.assertIn("cross_game_penalty", {item.kind for item in result.evidence})


if __name__ == "__main__":
    unittest.main()
