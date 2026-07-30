from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hagstrust.core.manifest import (
    BatchArtifact,
    BatchManifest,
    BatchParticipant,
    OptionalIdentitySignals,
    RankSnapshot,
)
from hagstrust.core.validation import ValidationResult


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        while True:
            chunk = fp.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class UploadArtifactRequest:
    artifact_external_id: str
    artifact_type: str
    sha256: str
    filename: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class UploadSessionRequest:
    game_key: str
    platform_key: str
    batch_external_id: str
    artifacts: tuple[UploadArtifactRequest, ...]


@dataclass(slots=True)
class PartnerBatchBuilder:
    game_key: str
    platform_key: str
    batch_external_id: str
    period_start: str | None = None
    period_end: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    _artifacts: list[BatchArtifact] = field(default_factory=list)
    _local_files: dict[str, Path] = field(default_factory=dict)

    def add_local_artifact(
        self,
        path: str | Path,
        artifact_external_id: str,
        artifact_type: str,
        match_external_id: str,
        participants: list[dict[str, Any]] | None = None,
        started_at: str | None = None,
        metadata: dict[str, Any] | None = None,
        sha256: str | None = None,
    ) -> "PartnerBatchBuilder":
        local_path = Path(path)
        artifact = BatchArtifact(
            artifact_external_id=artifact_external_id,
            artifact_type=artifact_type,
            sha256=sha256 or sha256_file(local_path),
            match_external_id=match_external_id,
            started_at=started_at,
            participants=tuple(
                _participant_from_sdk_dict(row) for row in (participants or [])
            ),
            metadata=dict(metadata or {}),
        )
        self._artifacts.append(artifact)
        self._local_files[artifact_external_id] = local_path
        return self

    def add_artifact_reference(
        self,
        artifact_external_id: str,
        artifact_type: str,
        sha256: str,
        match_external_id: str,
        participants: list[dict[str, Any]] | None = None,
        started_at: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> "PartnerBatchBuilder":
        self._artifacts.append(
            BatchArtifact(
                artifact_external_id=artifact_external_id,
                artifact_type=artifact_type,
                sha256=sha256,
                match_external_id=match_external_id,
                started_at=started_at,
                participants=tuple(
                    _participant_from_sdk_dict(row) for row in (participants or [])
                ),
                metadata=dict(metadata or {}),
            )
        )
        return self

    def to_manifest(self) -> BatchManifest:
        return BatchManifest(
            game_key=self.game_key,
            platform_key=self.platform_key,
            batch_external_id=self.batch_external_id,
            period_start=self.period_start,
            period_end=self.period_end,
            artifacts=tuple(self._artifacts),
            metadata=dict(self.metadata),
        )

    def validate(self) -> ValidationResult:
        return self.to_manifest().validate()

    def upload_session_request(self) -> UploadSessionRequest:
        requests: list[UploadArtifactRequest] = []
        for artifact in self._artifacts:
            local_path = self._local_files.get(artifact.artifact_external_id)
            filename = local_path.name if local_path else artifact.artifact_external_id
            size_bytes = local_path.stat().st_size if local_path and local_path.exists() else 0
            requests.append(
                UploadArtifactRequest(
                    artifact_external_id=artifact.artifact_external_id,
                    artifact_type=artifact.artifact_type,
                    sha256=artifact.sha256,
                    filename=filename,
                    size_bytes=size_bytes,
                )
            )
        return UploadSessionRequest(
            game_key=self.game_key,
            platform_key=self.platform_key,
            batch_external_id=self.batch_external_id,
            artifacts=tuple(requests),
        )


def _participant_from_sdk_dict(data: dict[str, Any]) -> BatchParticipant:
    rank = data.get("rank")
    signals = data.get("optional_identity_signals")
    return BatchParticipant(
        external_user_id=str(data.get("external_user_id", "")).strip(),
        display_name=data.get("display_name"),
        team=data.get("team"),
        rank=RankSnapshot.from_dict(rank) if isinstance(rank, dict) else None,
        optional_identity_signals=(
            OptionalIdentitySignals.from_dict(signals)
            if isinstance(signals, dict)
            else OptionalIdentitySignals()
        ),
        metadata=dict(data.get("metadata") or {}),
    )
