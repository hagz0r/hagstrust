from __future__ import annotations

import unittest

from hagstrust.core.features import FingerprintVector
from hagstrust.core.identity import AccountKey
from hagstrust.similarity import (
    SimilarityEvidenceConfig,
    build_candidate_from_search_result,
)
from hagstrust.vector import VectorSearchResult


class SimilarityCandidateTests(unittest.TestCase):
    def test_candidate_from_vector_search_payload(self) -> None:
        source_account = AccountKey(
            tenant_id="faceit",
            game_key="cs2",
            platform_key="faceit",
            external_user_id="player1",
        )
        source_fingerprint = FingerprintVector(
            tenant_id="faceit",
            game_key="cs2",
            platform_key="faceit",
            external_user_id="player1",
            feature_version="cs2_behavior:v1",
            vector=(1.0, 0.0),
            sample_count=10,
            completeness_score=1.0,
        )
        result = VectorSearchResult(
            point_id="point-2",
            score=0.9,
            payload={
                "tenant_id": "faceit",
                "game_key": "cs2",
                "platform_key": "faceit",
                "external_user_id": "player2",
                "sample_count": 10,
                "completeness_score": 0.8,
            },
        )

        candidate = build_candidate_from_search_result(
            source_account,
            source_fingerprint,
            result,
            SimilarityEvidenceConfig(model_version="test"),
        )

        self.assertEqual(candidate.candidate_account.external_user_id, "player2")
        self.assertEqual(candidate.similarity_score, 0.9)
        self.assertAlmostEqual(candidate.link_confidence, 0.72)
        self.assertIn("vector_similarity", {item.kind for item in candidate.evidence})


if __name__ == "__main__":
    unittest.main()
