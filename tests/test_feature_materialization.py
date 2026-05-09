from __future__ import annotations

import unittest

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.core.canonical import (
    CanonicalEvent,
    CanonicalEventType,
    CanonicalMatchBundle,
    CanonicalParticipant,
)
from hagstrust.features import build_fingerprints, group_feature_sets
from hagstrust.vector import vector_point_from_fingerprint


class FeatureMaterializationTests(unittest.TestCase):
    def test_group_and_build_game_and_universal_fingerprints(self) -> None:
        adapter = CS2Adapter()
        bundle = CanonicalMatchBundle(
            tenant_id="faceit",
            game_key="cs2",
            platform_key="faceit",
            match_external_id="match-1",
            participants=(
                CanonicalParticipant(
                    tenant_id="faceit",
                    game_key="cs2",
                    platform_key="faceit",
                    match_external_id="match-1",
                    external_user_id="player1",
                ),
            ),
            events=(
                CanonicalEvent(
                    tenant_id="faceit",
                    game_key="cs2",
                    platform_key="faceit",
                    match_external_id="match-1",
                    event_type=CanonicalEventType.WEAPON_FIRE,
                    actor_external_user_id="player1",
                    round_or_phase="1",
                    timestamp_ms=1000,
                    tick=100,
                    weapon="ak47",
                ),
                CanonicalEvent(
                    tenant_id="faceit",
                    game_key="cs2",
                    platform_key="faceit",
                    match_external_id="match-1",
                    event_type=CanonicalEventType.KILL,
                    actor_external_user_id="player1",
                    target_external_user_id="player2",
                    round_or_phase="1",
                    timestamp_ms=1200,
                    tick=120,
                    weapon="ak47",
                    metadata={"is_headshot": True},
                ),
            ),
            source_artifact_ids=("demo-1",),
            adapter_version="test",
            completeness_score=0.75,
            metadata={"total_rounds": 2},
        )

        features = adapter.extract_features(bundle)
        groups = group_feature_sets(features)
        fingerprints = build_fingerprints(adapter, features)
        points = [vector_point_from_fingerprint(item) for item in fingerprints]

        self.assertEqual(len(groups), 2)
        self.assertEqual(len(fingerprints), 4)
        self.assertEqual({point.payload["game_key"] for point in points}, {"cs2", "universal"})


if __name__ == "__main__":
    unittest.main()
