from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class BatchStatus(StrEnum):
    CREATED = "created"
    UPLOADING = "uploading"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ArtifactStatus(StrEnum):
    REGISTERED = "registered"
    UPLOADED = "uploaded"
    STORED = "stored"
    PARSED = "parsed"
    FAILED = "failed"
    EXPIRED = "expired"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


@dataclass(frozen=True, slots=True)
class TenantRecord:
    id: str
    slug: str
    display_name: str
    opt_in_global_network: bool = False
    raw_retention_days: int = 90
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AccountRecord:
    id: str
    tenant_id: str
    game_key: str
    platform_key: str
    external_user_id: str
    canonical_name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def natural_key(self) -> tuple[str, str, str, str]:
        return (
            self.tenant_id,
            self.game_key,
            self.platform_key,
            self.external_user_id,
        )


@dataclass(frozen=True, slots=True)
class MatchRecord:
    id: str
    tenant_id: str
    game_key: str
    platform_key: str
    external_match_id: str
    map_name: str | None = None
    started_at: datetime | None = None
    duration_seconds: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def natural_key(self) -> tuple[str, str, str, str]:
        return (
            self.tenant_id,
            self.game_key,
            self.platform_key,
            self.external_match_id,
        )


@dataclass(frozen=True, slots=True)
class MatchParticipantRecord:
    id: str
    match_id: str
    account_id: str
    team_name: str | None = None
    rounds_played: int | None = None
    side_history: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BatchRecord:
    id: str
    tenant_id: str
    game_key: str
    platform_key: str
    batch_external_id: str
    status: BatchStatus
    artifact_count: int
    period_start: datetime | None = None
    period_end: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def natural_key(self) -> tuple[str, str]:
        return (self.tenant_id, self.batch_external_id)


@dataclass(frozen=True, slots=True)
class RawArtifactRecord:
    id: str
    tenant_id: str
    game_key: str
    platform_key: str
    batch_id: str
    artifact_external_id: str
    artifact_type: str
    sha256: str
    object_key: str
    status: ArtifactStatus
    match_external_id: str | None = None
    expires_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def content_key(self) -> tuple[str, str]:
        return (self.tenant_id, self.sha256)


@dataclass(frozen=True, slots=True)
class FeatureSetRecord:
    id: str
    tenant_id: str
    game_key: str
    platform_key: str
    account_id: str
    feature_version: str
    scope: str
    values: dict[str, Any]
    match_id: str | None = None
    completeness_score: float = 1.0
    sample_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FingerprintRecord:
    id: str
    tenant_id: str
    game_key: str
    platform_key: str
    account_id: str
    feature_version: str
    qdrant_collection: str
    qdrant_point_id: str
    vector_checksum: str
    sample_count: int
    completeness_score: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProcessingJobRecord:
    id: str
    tenant_id: str
    job_type: str
    status: JobStatus
    input_payload: dict[str, Any]
    batch_id: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
