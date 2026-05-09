from __future__ import annotations

import unittest

from hagstrust.core.features import FingerprintVector
from hagstrust.vector import (
    collection_name_for_fingerprint,
    point_id_for_fingerprint,
    vector_point_from_fingerprint,
)


def fingerprint(
    game_key: str = "cs2",
    feature_version: str = "cs2_behavior:v1",
) -> FingerprintVector:
    return FingerprintVector(
        tenant_id="faceit",
        game_key=game_key,
        platform_key="faceit",
        external_user_id="player1",
        feature_version=feature_version,
        vector=(0.1, 0.2, 0.3),
        sample_count=12,
        completeness_score=0.9,
        metadata={"scope": "test"},
    )


class VectorIndexContractTests(unittest.TestCase):
    def test_game_fingerprint_collection_name_is_stable(self) -> None:
        self.assertEqual(
            collection_name_for_fingerprint(fingerprint()),
            "game_fingerprints__cs2__cs2_behavior_v1",
        )

    def test_universal_collection_name_is_stable(self) -> None:
        self.assertEqual(
            collection_name_for_fingerprint(
                fingerprint("universal", "universal_fps_traits:v1")
            ),
            "universal_traits__universal_fps_traits_v1",
        )

    def test_point_id_is_deterministic(self) -> None:
        first = point_id_for_fingerprint(fingerprint())
        second = point_id_for_fingerprint(fingerprint())

        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)

    def test_vector_point_payload_has_routing_fields(self) -> None:
        point = vector_point_from_fingerprint(fingerprint())

        self.assertEqual(point.payload["tenant_id"], "faceit")
        self.assertEqual(point.payload["game_key"], "cs2")
        self.assertEqual(point.payload["external_user_id"], "player1")
        self.assertEqual(point.payload["sample_count"], 12)


if __name__ == "__main__":
    unittest.main()
