from __future__ import annotations

import unittest

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.adapters.cs2.features import CS2_FEATURE_SPEC_V2
from hagstrust.core.canonical import (
    CanonicalEvent,
    CanonicalEventType,
    CanonicalMatchBundle,
    CanonicalParticipant,
)
from hagstrust.core.manifest import BatchManifest


VALID_SHA256 = "b" * 64


class CS2AdapterTests(unittest.TestCase):
    def test_manifest_validation_rejects_non_cs2_game(self) -> None:
        manifest = BatchManifest.from_dict(
            {
                "game_key": "valorant",
                "platform_key": "faceit",
                "batch_external_id": "batch-1",
                "artifacts": [
                    {
                        "artifact_external_id": "demo-1",
                        "artifact_type": "demo",
                        "sha256": VALID_SHA256,
                        "match_external_id": "match-1",
                    }
                ],
            }
        )

        result = CS2Adapter().validate_manifest(manifest)

        self.assertFalse(result.ok)
        self.assertIn("game_key", {issue.path for issue in result.errors})

    def test_extract_features_from_canonical_bundle(self) -> None:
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
                    tick=128,
                    weapon="ak47",
                    side="t",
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
                    tick=150,
                    weapon="ak47",
                    side="t",
                    metadata={"is_headshot": True},
                ),
                CanonicalEvent(
                    tenant_id="faceit",
                    game_key="cs2",
                    platform_key="faceit",
                    match_external_id="match-1",
                    event_type=CanonicalEventType.VIEW_SAMPLE,
                    actor_external_user_id="player1",
                    tick=100,
                    yaw=10.0,
                    pitch=2.0,
                ),
                CanonicalEvent(
                    tenant_id="faceit",
                    game_key="cs2",
                    platform_key="faceit",
                    match_external_id="match-1",
                    event_type=CanonicalEventType.VIEW_SAMPLE,
                    actor_external_user_id="player1",
                    tick=101,
                    yaw=60.0,
                    pitch=5.0,
                ),
            ),
            source_artifact_ids=("demo-1",),
            adapter_version="test",
            completeness_score=0.75,
            metadata={"total_rounds": 2},
        )

        feature_sets = CS2Adapter().extract_features(bundle)
        player_features = feature_sets[0].values

        # half_rounds = total_rounds / 2 = 1, so 1 kill on T side = 1.0 / round.
        self.assertEqual(feature_sets[0].external_user_id, "player1")
        self.assertEqual(player_features["combat.t.kills_per_round"], 1.0)
        self.assertEqual(player_features["combat.ct.kills_per_round"], 0.0)
        self.assertEqual(player_features["combat.t.headshot_rate"], 1.0)
        self.assertEqual(player_features["weapon.t.rifle_ratio"], 1.0)
        self.assertEqual(player_features["weapon.ct.rifle_ratio"], 0.0)
        self.assertGreater(player_features["aim.flick_rate"], 0.0)

    def test_fingerprint_vector_matches_feature_spec_order(self) -> None:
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
            events=(),
            source_artifact_ids=("demo-1",),
            adapter_version="test",
            completeness_score=0.5,
            metadata={"total_rounds": 1},
        )

        features = adapter.extract_features(bundle)
        fingerprint = adapter.build_game_fingerprint(features)

        self.assertEqual(len(fingerprint.vector), len(CS2_FEATURE_SPEC_V2.fields))
        self.assertEqual(fingerprint.feature_version, CS2_FEATURE_SPEC_V2.feature_version)


if __name__ == "__main__":
    unittest.main()
