from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, MutableMapping
from copy import deepcopy
from dataclasses import dataclass, fields, field, replace
from typing import TypeVar

from hagstrust.storage.container import StorageContainer
from hagstrust.storage.records import (
    AccountRecord,
    BatchRecord,
    FeatureSetRecord,
    FingerprintRecord,
    MatchParticipantRecord,
    MatchRecord,
    RawArtifactRecord,
)

RecordT = TypeVar("RecordT")


@dataclass(slots=True)
class InMemoryStorageState:
    accounts_by_id: dict[str, AccountRecord] = field(default_factory=dict)
    account_ids_by_natural_key: dict[Hashable, str] = field(default_factory=dict)
    batches_by_id: dict[str, BatchRecord] = field(default_factory=dict)
    batch_ids_by_natural_key: dict[Hashable, str] = field(default_factory=dict)
    raw_artifacts_by_id: dict[str, RawArtifactRecord] = field(default_factory=dict)
    raw_artifact_ids_by_external_key: dict[Hashable, str] = field(
        default_factory=dict
    )
    raw_artifact_ids_by_content_key: dict[Hashable, str] = field(default_factory=dict)
    matches_by_id: dict[str, MatchRecord] = field(default_factory=dict)
    match_ids_by_natural_key: dict[Hashable, str] = field(default_factory=dict)
    participants_by_id: dict[str, MatchParticipantRecord] = field(default_factory=dict)
    participant_ids_by_match_account: dict[Hashable, str] = field(default_factory=dict)
    feature_sets_by_id: dict[str, FeatureSetRecord] = field(default_factory=dict)
    feature_set_ids_by_natural_key: dict[Hashable, str] = field(default_factory=dict)
    fingerprints_by_id: dict[str, FingerprintRecord] = field(default_factory=dict)
    fingerprint_ids_by_natural_key: dict[Hashable, str] = field(default_factory=dict)

    def copy(self) -> InMemoryStorageState:
        return InMemoryStorageState(
            **{
                storage_field.name: dict(getattr(self, storage_field.name))
                for storage_field in fields(self)
            }
        )

    def restore(self, snapshot: InMemoryStorageState) -> None:
        for storage_field in fields(self):
            current = getattr(self, storage_field.name)
            current.clear()
            current.update(getattr(snapshot, storage_field.name))


IndexSpec = tuple[str, MutableMapping[Hashable, str], Callable[[RecordT], Hashable]]


def _clone(record: RecordT) -> RecordT:
    return deepcopy(record)


def _record_id(record: object) -> str:
    return getattr(record, "id")


def _resolve_target_id(
    record: RecordT,
    records_by_id: MutableMapping[str, RecordT],
    index_specs: Iterable[IndexSpec[RecordT]],
) -> str:
    claimed_ids: set[str] = set()
    record_id = _record_id(record)
    if record_id in records_by_id:
        claimed_ids.add(record_id)
    for _, index, key_fn in index_specs:
        existing_id = index.get(key_fn(record))
        if existing_id is not None:
            claimed_ids.add(existing_id)
    if len(claimed_ids) > 1:
        raise ValueError(f"record conflicts with multiple existing rows: {claimed_ids}")
    return next(iter(claimed_ids), record_id)


def _upsert_record(
    record: RecordT,
    records_by_id: MutableMapping[str, RecordT],
    index_specs: Iterable[IndexSpec[RecordT]],
) -> RecordT:
    specs = tuple(index_specs)
    target_id = _resolve_target_id(record, records_by_id, specs)
    stored_record = record if _record_id(record) == target_id else replace(record, id=target_id)

    for index_name, index, key_fn in specs:
        claimed_id = index.get(key_fn(stored_record))
        if claimed_id is not None and claimed_id != target_id:
            raise ValueError(f"{index_name} key already belongs to {claimed_id!r}")

    existing = records_by_id.get(target_id)
    if existing is not None:
        for _, index, key_fn in specs:
            index.pop(key_fn(existing), None)

    stored_record = _clone(stored_record)
    records_by_id[target_id] = stored_record
    for _, index, key_fn in specs:
        index[key_fn(stored_record)] = target_id
    return _clone(stored_record)


def _get_by_index(
    key: Hashable,
    records_by_id: MutableMapping[str, RecordT],
    index: MutableMapping[Hashable, str],
) -> RecordT | None:
    record_id = index.get(key)
    if record_id is None:
        return None
    record = records_by_id.get(record_id)
    return None if record is None else _clone(record)


class InMemoryAccountRepository:
    def __init__(self, state: InMemoryStorageState) -> None:
        self._state = state

    def get_by_id(self, account_id: str) -> AccountRecord | None:
        record = self._state.accounts_by_id.get(account_id)
        return None if record is None else _clone(record)

    def get_by_natural_key(
        self,
        tenant_id: str,
        game_key: str,
        platform_key: str,
        external_user_id: str,
    ) -> AccountRecord | None:
        return _get_by_index(
            (tenant_id, game_key, platform_key, external_user_id),
            self._state.accounts_by_id,
            self._state.account_ids_by_natural_key,
        )

    def upsert(self, record: AccountRecord) -> AccountRecord:
        return _upsert_record(
            record,
            self._state.accounts_by_id,
            (
                (
                    "accounts_natural_key",
                    self._state.account_ids_by_natural_key,
                    AccountRecord.natural_key,
                ),
            ),
        )


class InMemoryBatchRepository:
    def __init__(self, state: InMemoryStorageState) -> None:
        self._state = state

    def get_by_id(self, batch_id: str) -> BatchRecord | None:
        record = self._state.batches_by_id.get(batch_id)
        return None if record is None else _clone(record)

    def get_by_natural_key(
        self, tenant_id: str, batch_external_id: str
    ) -> BatchRecord | None:
        return _get_by_index(
            (tenant_id, batch_external_id),
            self._state.batches_by_id,
            self._state.batch_ids_by_natural_key,
        )

    def upsert(self, record: BatchRecord) -> BatchRecord:
        return _upsert_record(
            record,
            self._state.batches_by_id,
            (
                (
                    "batches_natural_key",
                    self._state.batch_ids_by_natural_key,
                    BatchRecord.natural_key,
                ),
            ),
        )


class InMemoryRawArtifactRepository:
    def __init__(self, state: InMemoryStorageState) -> None:
        self._state = state

    def get_by_id(self, artifact_id: str) -> RawArtifactRecord | None:
        record = self._state.raw_artifacts_by_id.get(artifact_id)
        return None if record is None else _clone(record)

    def get_by_content_key(
        self, tenant_id: str, sha256: str
    ) -> RawArtifactRecord | None:
        return _get_by_index(
            (tenant_id, sha256),
            self._state.raw_artifacts_by_id,
            self._state.raw_artifact_ids_by_content_key,
        )

    def get_by_external_key(
        self, tenant_id: str, artifact_external_id: str
    ) -> RawArtifactRecord | None:
        return _get_by_index(
            (tenant_id, artifact_external_id),
            self._state.raw_artifacts_by_id,
            self._state.raw_artifact_ids_by_external_key,
        )

    def upsert(self, record: RawArtifactRecord) -> RawArtifactRecord:
        return _upsert_record(
            record,
            self._state.raw_artifacts_by_id,
            (
                (
                    "raw_artifacts_external_key",
                    self._state.raw_artifact_ids_by_external_key,
                    lambda row: (row.tenant_id, row.artifact_external_id),
                ),
                (
                    "raw_artifacts_content_key",
                    self._state.raw_artifact_ids_by_content_key,
                    RawArtifactRecord.content_key,
                ),
            ),
        )


class InMemoryMatchRepository:
    def __init__(self, state: InMemoryStorageState) -> None:
        self._state = state

    def get_by_id(self, match_id: str) -> MatchRecord | None:
        record = self._state.matches_by_id.get(match_id)
        return None if record is None else _clone(record)

    def get_by_natural_key(
        self,
        tenant_id: str,
        game_key: str,
        platform_key: str,
        external_match_id: str,
    ) -> MatchRecord | None:
        return _get_by_index(
            (tenant_id, game_key, platform_key, external_match_id),
            self._state.matches_by_id,
            self._state.match_ids_by_natural_key,
        )

    def upsert_match(self, record: MatchRecord) -> MatchRecord:
        return _upsert_record(
            record,
            self._state.matches_by_id,
            (
                (
                    "matches_natural_key",
                    self._state.match_ids_by_natural_key,
                    MatchRecord.natural_key,
                ),
            ),
        )

    def upsert_participant(
        self, record: MatchParticipantRecord
    ) -> MatchParticipantRecord:
        return _upsert_record(
            record,
            self._state.participants_by_id,
            (
                (
                    "match_participants_natural_key",
                    self._state.participant_ids_by_match_account,
                    lambda row: (row.match_id, row.account_id),
                ),
            ),
        )


class InMemoryFeatureRepository:
    def __init__(self, state: InMemoryStorageState) -> None:
        self._state = state

    def upsert_feature_set(self, record: FeatureSetRecord) -> FeatureSetRecord:
        return _upsert_record(
            record,
            self._state.feature_sets_by_id,
            (
                (
                    "feature_sets_natural_key",
                    self._state.feature_set_ids_by_natural_key,
                    lambda row: (
                        row.account_id,
                        row.match_id,
                        row.feature_version,
                        row.scope,
                    ),
                ),
            ),
        )

    def list_feature_sets(
        self,
        account_id: str,
        feature_version: str,
        scope: str | None = None,
    ) -> list[FeatureSetRecord]:
        return [
            _clone(record)
            for record in self._state.feature_sets_by_id.values()
            if record.account_id == account_id
            and record.feature_version == feature_version
            and (scope is None or record.scope == scope)
        ]


class InMemoryFingerprintRepository:
    def __init__(self, state: InMemoryStorageState) -> None:
        self._state = state

    def upsert_fingerprint(self, record: FingerprintRecord) -> FingerprintRecord:
        return _upsert_record(
            record,
            self._state.fingerprints_by_id,
            (
                (
                    "fingerprints_natural_key",
                    self._state.fingerprint_ids_by_natural_key,
                    lambda row: (row.account_id, row.feature_version, row.game_key),
                ),
            ),
        )

    def get_by_account_and_version(
        self,
        account_id: str,
        feature_version: str,
    ) -> FingerprintRecord | None:
        for record in self._state.fingerprints_by_id.values():
            if (
                record.account_id == account_id
                and record.feature_version == feature_version
            ):
                return _clone(record)
        return None


class InMemoryStorage(StorageContainer):
    __slots__ = ("_state", "_snapshot")

    def __init__(self, state: InMemoryStorageState | None = None) -> None:
        self._state = state if state is not None else InMemoryStorageState()
        self._snapshot: InMemoryStorageState | None = None
        super().__init__(
            accounts=InMemoryAccountRepository(self._state),
            batches=InMemoryBatchRepository(self._state),
            raw_artifacts=InMemoryRawArtifactRepository(self._state),
            matches=InMemoryMatchRepository(self._state),
            features=InMemoryFeatureRepository(self._state),
            fingerprints=InMemoryFingerprintRepository(self._state),
        )

    @property
    def state(self) -> InMemoryStorageState:
        return self._state

    def __enter__(self) -> InMemoryStorage:
        self._snapshot = self._state.copy()
        return self

    def commit(self) -> None:
        self._snapshot = None

    def rollback(self) -> None:
        if self._snapshot is not None:
            self._state.restore(self._snapshot)
            self._snapshot = None
