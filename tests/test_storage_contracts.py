from __future__ import annotations

import unittest

from hagstrust.storage import canonical_events_key, feature_export_key, raw_artifact_key
from hagstrust.storage.records import AccountRecord, BatchRecord, BatchStatus


class ObjectKeyTests(unittest.TestCase):
    def test_raw_artifact_key_is_stable_and_sanitized(self) -> None:
        key = raw_artifact_key(
            tenant_id="Faceit EU",
            game_key="cs2",
            artifact_id="demo/123",
            filename="match 1.dem",
        )

        self.assertEqual(key, "raw/Faceit_EU/cs2/demo_123/match_1.dem")

    def test_canonical_and_feature_keys_include_versioned_scope(self) -> None:
        self.assertEqual(
            canonical_events_key("faceit", "cs2", "match-1"),
            "canonical/faceit/cs2/match-1/events.parquet",
        )
        self.assertEqual(
            feature_export_key(
                "faceit",
                "cs2",
                "cs2_behavior:v1",
                "player_match",
                "match-1.parquet",
            ),
            "features/faceit/cs2/cs2_behavior_v1/player_match/match-1.parquet",
        )


class StorageRecordTests(unittest.TestCase):
    def test_account_natural_key_matches_enterprise_identity_boundary(self) -> None:
        record = AccountRecord(
            id="acc-1",
            tenant_id="faceit",
            game_key="cs2",
            platform_key="faceit",
            external_user_id="player1",
        )

        self.assertEqual(record.natural_key(), ("faceit", "cs2", "faceit", "player1"))

    def test_batch_natural_key_is_tenant_scoped(self) -> None:
        record = BatchRecord(
            id="batch-1",
            tenant_id="faceit",
            game_key="cs2",
            platform_key="faceit",
            batch_external_id="week-1",
            status=BatchStatus.CREATED,
            artifact_count=3,
        )

        self.assertEqual(record.natural_key(), ("faceit", "week-1"))


if __name__ == "__main__":
    unittest.main()
