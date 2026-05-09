from __future__ import annotations

import unittest

from hagstrust.core import (
    AccountKey,
    BatchManifest,
    FeatureField,
    FeatureSpec,
    TenantNetworkPolicy,
    UNIVERSAL_TRAITS_V1,
)
from hagstrust.core.canonical import CanonicalEvent


VALID_SHA256 = "a" * 64


class BatchManifestTests(unittest.TestCase):
    def test_valid_manifest_round_trip(self) -> None:
        payload = {
            "schema_version": "batch_manifest.v1",
            "game_key": "cs2",
            "platform_key": "faceit",
            "batch_external_id": "faceit-week-2026-18",
            "period_start": "2026-04-27T00:00:00Z",
            "period_end": "2026-05-04T00:00:00Z",
            "artifacts": [
                {
                    "artifact_external_id": "demo-123",
                    "artifact_type": "demo",
                    "sha256": VALID_SHA256,
                    "match_external_id": "match-123",
                    "participants": [
                        {
                            "external_user_id": "player1",
                            "display_name": "player1",
                            "rank": {"system": "faceit", "value": "10"},
                        }
                    ],
                }
            ],
        }

        manifest = BatchManifest.from_dict(payload)
        result = manifest.validate()

        self.assertTrue(result.ok)
        self.assertEqual(manifest.to_dict()["game_key"], "cs2")

    def test_invalid_manifest_reports_required_errors(self) -> None:
        manifest = BatchManifest.from_dict(
            {
                "game_key": "",
                "platform_key": "faceit",
                "batch_external_id": "bad",
                "period_start": "2026-05-04T00:00:00Z",
                "period_end": "2026-04-27T00:00:00Z",
                "artifacts": [
                    {
                        "artifact_external_id": "demo-123",
                        "artifact_type": "unsupported",
                        "sha256": "bad",
                        "match_external_id": "match-123",
                    }
                ],
            }
        )

        result = manifest.validate()
        error_paths = {issue.path for issue in result.errors}

        self.assertFalse(result.ok)
        self.assertIn("game_key", error_paths)
        self.assertIn("period_end", error_paths)
        self.assertIn("artifacts[0].artifact_type", error_paths)
        self.assertIn("artifacts[0].sha256", error_paths)


class FeatureSpecTests(unittest.TestCase):
    def test_vectorize_uses_declared_order_and_defaults(self) -> None:
        spec = FeatureSpec(
            name="test",
            game_key="test_game",
            version="v1",
            fields=(
                FeatureField("b", "float", 0.2),
                FeatureField("a", "float", 0.1),
            ),
        )

        self.assertEqual(spec.ordered_names, ("b", "a"))
        self.assertEqual(spec.vectorize({"a": 0.9}), [0.2, 0.9])

    def test_universal_traits_are_bounded(self) -> None:
        result = UNIVERSAL_TRAITS_V1.validate_values({"raw_mechanics": 1.5})

        self.assertFalse(result.ok)
        self.assertEqual(result.errors[0].path, "raw_mechanics")


class IdentityTests(unittest.TestCase):
    def test_network_policy_requires_opt_in(self) -> None:
        policy = TenantNetworkPolicy(
            tenant_id="faceit",
            opt_in_global_network=True,
            allowed_game_keys=("cs2",),
        )

        self.assertTrue(policy.allows_global_search_for_game("cs2"))
        self.assertFalse(policy.allows_global_search_for_game("valorant"))

    def test_account_key_is_stable(self) -> None:
        key = AccountKey(
            tenant_id="faceit",
            game_key="cs2",
            platform_key="faceit",
            external_user_id="player1",
        )

        self.assertEqual(key.stable_key(), "faceit:cs2:faceit:player1")


class CanonicalEventTests(unittest.TestCase):
    def test_event_record_keeps_common_columns(self) -> None:
        event = CanonicalEvent(
            tenant_id="faceit",
            game_key="cs2",
            platform_key="faceit",
            match_external_id="match-123",
            event_type="weapon_fire",
            actor_external_user_id="player1",
            tick=100,
            weapon="ak47",
        )

        record = event.to_record()

        self.assertEqual(record["event_type"], "weapon_fire")
        self.assertEqual(record["actor_external_user_id"], "player1")
        self.assertEqual(record["weapon"], "ak47")


if __name__ == "__main__":
    unittest.main()
