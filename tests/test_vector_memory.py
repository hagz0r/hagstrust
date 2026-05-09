from __future__ import annotations

import unittest

from hagstrust.core.features import FingerprintVector
from hagstrust.vector import (
    InMemoryVectorIndex,
    VectorPoint,
    global_network_filter,
    same_game_filter,
    search_similar_fingerprints,
    upsert_fingerprints,
)


def fingerprint(
    external_user_id: str,
    vector: tuple[float, ...],
    *,
    tenant_id: str = "faceit",
    game_key: str = "cs2",
    platform_key: str = "faceit",
    feature_version: str = "cs2_behavior:v1",
) -> FingerprintVector:
    return FingerprintVector(
        tenant_id=tenant_id,
        game_key=game_key,
        platform_key=platform_key,
        external_user_id=external_user_id,
        feature_version=feature_version,
        vector=vector,
        sample_count=10,
        completeness_score=1.0,
        metadata={},
    )


def point(
    point_id: str,
    vector: tuple[float, ...],
    *,
    tenant_id: str = "faceit",
    game_key: str = "cs2",
    platform_key: str = "faceit",
    external_user_id: str | None = None,
) -> VectorPoint:
    return VectorPoint(
        id=point_id,
        vector=vector,
        payload={
            "tenant_id": tenant_id,
            "game_key": game_key,
            "platform_key": platform_key,
            "external_user_id": external_user_id or point_id,
        },
    )


class InMemoryVectorIndexTests(unittest.TestCase):
    def test_search_orders_by_cosine_similarity_descending(self) -> None:
        index = InMemoryVectorIndex()
        source = fingerprint("source", (1.0, 0.0))
        upsert_fingerprints(
            index,
            [
                fingerprint("far", (-1.0, 0.0)),
                fingerprint("close", (0.9, 0.1)),
                fingerprint("middle", (0.1, 0.9)),
            ],
        )

        results = search_similar_fingerprints(index, source, limit=3)

        self.assertEqual(
            [result.payload["external_user_id"] for result in results],
            ["close", "middle", "far"],
        )

    def test_same_game_filter_limits_results_and_excludes_source(self) -> None:
        index = InMemoryVectorIndex()
        index.ensure_collection("players", 2)
        index.upsert(
            "players",
            [
                point("source", (1.0, 0.0)),
                point("same-game", (0.9, 0.1)),
                point("other-tenant", (1.0, 0.0), tenant_id="riot"),
                point("other-game", (1.0, 0.0), game_key="valorant"),
            ],
        )

        results = index.search(
            "players",
            (1.0, 0.0),
            limit=10,
            filters=same_game_filter("faceit", "cs2", "source"),
        )

        self.assertEqual(
            [result.payload["external_user_id"] for result in results],
            ["same-game"],
        )

    def test_global_filter_limits_opted_in_tenants_games_and_source(self) -> None:
        index = InMemoryVectorIndex()
        index.ensure_collection("players", 2)
        index.upsert(
            "players",
            [
                point("source", (1.0, 0.0)),
                point("same-tenant", (0.9, 0.1)),
                point("opted-tenant", (0.8, 0.2), tenant_id="riot"),
                point("not-opted", (1.0, 0.0), tenant_id="steam"),
                point("wrong-game", (1.0, 0.0), game_key="valorant"),
            ],
        )

        results = index.search(
            "players",
            (1.0, 0.0),
            limit=10,
            filters=global_network_filter(
                opted_in_tenant_ids=("faceit", "riot"),
                game_keys=("cs2",),
                exclude_account_key=("faceit", "cs2", "faceit", "source"),
            ),
        )

        self.assertEqual(
            [result.payload["external_user_id"] for result in results],
            ["same-tenant", "opted-tenant"],
        )

    def test_collection_size_validation(self) -> None:
        index = InMemoryVectorIndex()

        with self.assertRaises(ValueError):
            index.ensure_collection("empty", 0)

        index.ensure_collection("players", 2)
        with self.assertRaises(ValueError):
            index.ensure_collection("players", 3)
        with self.assertRaises(ValueError):
            index.upsert("players", [point("wrong-size", (1.0, 2.0, 3.0))])
        with self.assertRaises(ValueError):
            index.search("players", (1.0,), limit=10)

    def test_upsert_fingerprints_rejects_mixed_sizes_in_same_collection(self) -> None:
        index = InMemoryVectorIndex()

        with self.assertRaises(ValueError):
            upsert_fingerprints(
                index,
                [
                    fingerprint("first", (1.0, 0.0)),
                    fingerprint("second", (1.0, 0.0, 0.0)),
                ],
            )


if __name__ == "__main__":
    unittest.main()
