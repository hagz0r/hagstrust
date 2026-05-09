from __future__ import annotations

from dataclasses import dataclass
from types import TracebackType
from typing import Self

from hagstrust.storage.repositories import (
    AccountRepository,
    BatchRepository,
    FeatureRepository,
    FingerprintRepository,
    MatchRepository,
    RawArtifactRepository,
)


@dataclass(slots=True)
class StorageContainer:
    accounts: AccountRepository
    batches: BatchRepository
    raw_artifacts: RawArtifactRepository
    matches: MatchRepository
    features: FeatureRepository
    fingerprints: FingerprintRepository

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        return None

    def commit(self) -> None:
        """Hook for transactional implementations."""

    def rollback(self) -> None:
        """Hook for transactional implementations."""

