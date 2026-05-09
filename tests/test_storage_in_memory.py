from __future__ import annotations

import unittest
from dataclasses import replace

from hagstrust.storage import InMemoryStorage
from hagstrust.storage.records import (
    AccountRecord,
    ArtifactStatus,
    BatchRecord,
    BatchStatus,
    FeatureSetRecord,
    FingerprintRecord,
    MatchRecord,
    RawArtifactRecord,
)


class InMemoryStorageTests(unittest.TestCase):
    def test_batch_upsert_is_idempotent_and_uses_natural_key_lookup(self) -> None:
        storage = InMemoryStorage()
        batch = BatchRecord(
            id="batch-1",
            tenant_id="tenant-1",
            game_key="cs2",
            platform_key="faceit",
            batch_external_id="week-1",
            status=BatchStatus.CREATED,
            artifact_count=1,
        )

        first = storage.batches.upsert(batch)
        second = storage.batches.upsert(batch)
        self.assertEqual(first, second)
        self.assertEqual(
            storage.batches.get_by_natural_key("tenant-1", "week-1"),
            first,
        )

        updated = replace(
            batch,
            id="batch-2",
            status=BatchStatus.COMPLETED,
            artifact_count=2,
        )
        saved = storage.batches.upsert(updated)
        self.assertEqual(saved.id, "batch-1")
        self.assertEqual(saved.status, BatchStatus.COMPLETED)
        self.assertEqual(saved.artifact_count, 2)
        self.assertIsNone(storage.batches.get_by_id("batch-2"))

    def test_account_and_match_upsert_deduplicate_by_natural_key(self) -> None:
        storage = InMemoryStorage()
        account = AccountRecord(
            id="account-1",
            tenant_id="tenant-1",
            game_key="cs2",
            platform_key="faceit",
            external_user_id="player-1",
        )
        match = MatchRecord(
            id="match-1",
            tenant_id="tenant-1",
            game_key="cs2",
            platform_key="faceit",
            external_match_id="external-match-1",
        )

        storage.accounts.upsert(account)
        saved_account = storage.accounts.upsert(
            replace(account, id="account-2", canonical_name="Player One")
        )
        self.assertEqual(saved_account.id, "account-1")
        self.assertEqual(saved_account.canonical_name, "Player One")
        self.assertEqual(
            storage.accounts.get_by_natural_key(
                "tenant-1",
                "cs2",
                "faceit",
                "player-1",
            ),
            saved_account,
        )

        storage.matches.upsert_match(match)
        saved_match = storage.matches.upsert_match(
            replace(match, id="match-2", map_name="de_mirage")
        )
        self.assertEqual(saved_match.id, "match-1")
        self.assertEqual(saved_match.map_name, "de_mirage")
        self.assertEqual(
            storage.matches.get_by_natural_key(
                "tenant-1",
                "cs2",
                "faceit",
                "external-match-1",
            ),
            saved_match,
        )

    def test_raw_artifact_upsert_deduplicates_by_content_key(self) -> None:
        storage = InMemoryStorage()
        artifact = RawArtifactRecord(
            id="artifact-1",
            tenant_id="tenant-1",
            game_key="cs2",
            platform_key="faceit",
            batch_id="batch-1",
            artifact_external_id="demo-1",
            artifact_type="demo",
            sha256="sha-1",
            object_key="raw/tenant-1/cs2/artifact-1/original.dem",
            status=ArtifactStatus.UPLOADED,
        )

        storage.raw_artifacts.upsert(artifact)
        duplicate = storage.raw_artifacts.upsert(
            replace(
                artifact,
                id="artifact-2",
                artifact_external_id="demo-2",
                object_key="raw/tenant-1/cs2/artifact-2/original.dem",
                status=ArtifactStatus.STORED,
            )
        )

        self.assertEqual(duplicate.id, "artifact-1")
        self.assertEqual(duplicate.status, ArtifactStatus.STORED)
        self.assertIsNone(storage.raw_artifacts.get_by_id("artifact-2"))
        self.assertEqual(
            storage.raw_artifacts.get_by_content_key("tenant-1", "sha-1"),
            duplicate,
        )

    def test_feature_and_fingerprint_lookups_use_enterprise_keys(self) -> None:
        storage = InMemoryStorage()
        feature = FeatureSetRecord(
            id="feature-1",
            tenant_id="tenant-1",
            game_key="cs2",
            platform_key="faceit",
            account_id="account-1",
            feature_version="cs2_behavior:v1",
            scope="account_rollup",
            match_id=None,
            values={"opening_duel_rate": 0.42},
        )
        fingerprint = FingerprintRecord(
            id="fingerprint-1",
            tenant_id="tenant-1",
            game_key="cs2",
            platform_key="faceit",
            account_id="account-1",
            feature_version="cs2_behavior:v1",
            qdrant_collection="cs2_players",
            qdrant_point_id="point-1",
            vector_checksum="checksum-1",
            sample_count=12,
            completeness_score=0.98,
        )

        storage.features.upsert_feature_set(feature)
        updated_feature = storage.features.upsert_feature_set(
            replace(
                feature,
                id="feature-2",
                values={"opening_duel_rate": 0.5},
                sample_count=3,
            )
        )
        self.assertEqual(updated_feature.id, "feature-1")
        self.assertEqual(
            storage.features.list_feature_sets(
                "account-1",
                "cs2_behavior:v1",
                "account_rollup",
            ),
            [updated_feature],
        )

        storage.fingerprints.upsert_fingerprint(fingerprint)
        updated_fingerprint = storage.fingerprints.upsert_fingerprint(
            replace(
                fingerprint,
                id="fingerprint-2",
                vector_checksum="checksum-2",
                sample_count=13,
            )
        )
        self.assertEqual(updated_fingerprint.id, "fingerprint-1")
        self.assertEqual(updated_fingerprint.vector_checksum, "checksum-2")
        self.assertEqual(
            storage.fingerprints.get_by_account_and_version(
                "account-1",
                "cs2_behavior:v1",
            ),
            updated_fingerprint,
        )

    def test_in_memory_storage_rolls_back_context_on_exception(self) -> None:
        storage = InMemoryStorage()
        account = AccountRecord(
            id="account-1",
            tenant_id="tenant-1",
            game_key="cs2",
            platform_key="faceit",
            external_user_id="player-1",
        )

        with self.assertRaises(RuntimeError):
            with storage as uow:
                uow.accounts.upsert(account)
                raise RuntimeError("abort")

        self.assertIsNone(storage.accounts.get_by_id("account-1"))
        with storage as uow:
            uow.accounts.upsert(account)
        self.assertEqual(storage.accounts.get_by_id("account-1"), account)


if __name__ == "__main__":
    unittest.main()
