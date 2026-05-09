from __future__ import annotations

from typing import Protocol

from hagstrust.storage.records import (
    AccountRecord,
    BatchRecord,
    FeatureSetRecord,
    FingerprintRecord,
    MatchParticipantRecord,
    MatchRecord,
    RawArtifactRecord,
)


class BatchRepository(Protocol):
    def get_by_id(self, batch_id: str) -> BatchRecord | None:
        ...

    def get_by_natural_key(
        self, tenant_id: str, batch_external_id: str
    ) -> BatchRecord | None:
        ...

    def upsert(self, record: BatchRecord) -> BatchRecord:
        ...


class RawArtifactRepository(Protocol):
    def get_by_id(self, artifact_id: str) -> RawArtifactRecord | None:
        ...

    def get_by_content_key(
        self, tenant_id: str, sha256: str
    ) -> RawArtifactRecord | None:
        ...

    def upsert(self, record: RawArtifactRecord) -> RawArtifactRecord:
        ...


class AccountRepository(Protocol):
    def get_by_id(self, account_id: str) -> AccountRecord | None:
        ...

    def get_by_natural_key(
        self,
        tenant_id: str,
        game_key: str,
        platform_key: str,
        external_user_id: str,
    ) -> AccountRecord | None:
        ...

    def upsert(self, record: AccountRecord) -> AccountRecord:
        ...


class MatchRepository(Protocol):
    def get_by_id(self, match_id: str) -> MatchRecord | None:
        ...

    def get_by_natural_key(
        self,
        tenant_id: str,
        game_key: str,
        platform_key: str,
        external_match_id: str,
    ) -> MatchRecord | None:
        ...

    def upsert_match(self, record: MatchRecord) -> MatchRecord:
        ...

    def upsert_participant(
        self, record: MatchParticipantRecord
    ) -> MatchParticipantRecord:
        ...


class FeatureRepository(Protocol):
    def upsert_feature_set(self, record: FeatureSetRecord) -> FeatureSetRecord:
        ...

    def list_feature_sets(
        self,
        account_id: str,
        feature_version: str,
        scope: str | None = None,
    ) -> list[FeatureSetRecord]:
        ...


class FingerprintRepository(Protocol):
    def upsert_fingerprint(self, record: FingerprintRecord) -> FingerprintRecord:
        ...

    def get_by_account_and_version(
        self,
        account_id: str,
        feature_version: str,
    ) -> FingerprintRecord | None:
        ...
