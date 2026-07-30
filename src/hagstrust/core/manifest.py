from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from hagstrust.core.validation import ValidationResult

MANIFEST_SCHEMA_VERSION = "batch_manifest.v1"
SUPPORTED_ARTIFACT_TYPES = {"demo", "replay", "telemetry_json", "telemetry_parquet"}
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _clean_optional(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _clean_required(value: Any) -> str:
    text = _clean_optional(value)
    return text or ""


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


@dataclass(frozen=True, slots=True)
class RankSnapshot:
    system: str
    value: str
    confidence: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "RankSnapshot | None":
        if not data:
            return None
        return cls(
            system=_clean_required(data.get("system")),
            value=_clean_required(data.get("value")),
            confidence=data.get("confidence"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "system": self.system,
            "value": self.value,
            "confidence": self.confidence,
        }


@dataclass(frozen=True, slots=True)
class OptionalIdentitySignals:
    hashed_email: str | None = None
    hashed_phone: str | None = None
    hashed_device_id: str | None = None
    external_global_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "OptionalIdentitySignals":
        data = data or {}
        return cls(
            hashed_email=_clean_optional(data.get("hashed_email")),
            hashed_phone=_clean_optional(data.get("hashed_phone")),
            hashed_device_id=_clean_optional(data.get("hashed_device_id")),
            external_global_id=_clean_optional(data.get("external_global_id")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "hashed_email": self.hashed_email,
            "hashed_phone": self.hashed_phone,
            "hashed_device_id": self.hashed_device_id,
            "external_global_id": self.external_global_id,
        }


@dataclass(frozen=True, slots=True)
class BatchParticipant:
    external_user_id: str
    display_name: str | None = None
    team: str | None = None
    rank: RankSnapshot | None = None
    optional_identity_signals: OptionalIdentitySignals = field(
        default_factory=OptionalIdentitySignals
    )
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BatchParticipant":
        return cls(
            external_user_id=_clean_required(data.get("external_user_id")),
            display_name=_clean_optional(data.get("display_name")),
            team=_clean_optional(data.get("team")),
            rank=RankSnapshot.from_dict(data.get("rank")),
            optional_identity_signals=OptionalIdentitySignals.from_dict(
                data.get("optional_identity_signals")
            ),
            metadata=dict(data.get("metadata") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "external_user_id": self.external_user_id,
            "display_name": self.display_name,
            "team": self.team,
            "rank": self.rank.to_dict() if self.rank else None,
            "optional_identity_signals": self.optional_identity_signals.to_dict(),
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class BatchArtifact:
    artifact_external_id: str
    artifact_type: str
    sha256: str
    match_external_id: str
    started_at: str | None = None
    participants: tuple[BatchParticipant, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BatchArtifact":
        return cls(
            artifact_external_id=_clean_required(data.get("artifact_external_id")),
            artifact_type=_clean_required(data.get("artifact_type")),
            sha256=_clean_required(data.get("sha256")),
            match_external_id=_clean_required(data.get("match_external_id")),
            started_at=_clean_optional(data.get("started_at")),
            participants=tuple(
                BatchParticipant.from_dict(row)
                for row in data.get("participants", [])
                if isinstance(row, dict)
            ),
            metadata=dict(data.get("metadata") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_external_id": self.artifact_external_id,
            "artifact_type": self.artifact_type,
            "sha256": self.sha256,
            "match_external_id": self.match_external_id,
            "started_at": self.started_at,
            "participants": [participant.to_dict() for participant in self.participants],
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class BatchManifest:
    game_key: str
    platform_key: str
    batch_external_id: str
    period_start: str | None
    period_end: str | None
    artifacts: tuple[BatchArtifact, ...]
    schema_version: str = MANIFEST_SCHEMA_VERSION
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BatchManifest":
        return cls(
            schema_version=_clean_required(
                data.get("schema_version") or MANIFEST_SCHEMA_VERSION
            ),
            game_key=_clean_required(data.get("game_key")),
            platform_key=_clean_required(data.get("platform_key")),
            batch_external_id=_clean_required(data.get("batch_external_id")),
            period_start=_clean_optional(data.get("period_start")),
            period_end=_clean_optional(data.get("period_end")),
            artifacts=tuple(
                BatchArtifact.from_dict(row)
                for row in data.get("artifacts", [])
                if isinstance(row, dict)
            ),
            metadata=dict(data.get("metadata") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "game_key": self.game_key,
            "platform_key": self.platform_key,
            "batch_external_id": self.batch_external_id,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "metadata": self.metadata,
        }

    def validate(self) -> ValidationResult:
        result = ValidationResult()

        if self.schema_version != MANIFEST_SCHEMA_VERSION:
            result.add_error(
                "schema_version",
                f"expected {MANIFEST_SCHEMA_VERSION}, got {self.schema_version!r}",
            )
        for field_name in ["game_key", "platform_key", "batch_external_id"]:
            if not getattr(self, field_name):
                result.add_error(field_name, "required field is missing")

        if not self.artifacts:
            result.add_error("artifacts", "at least one artifact is required")

        try:
            period_start = _parse_datetime(self.period_start)
            period_end = _parse_datetime(self.period_end)
        except ValueError as err:
            result.add_error("period", f"invalid ISO-8601 datetime: {err}")
            period_start = None
            period_end = None

        if period_start and period_end and period_end <= period_start:
            result.add_error("period_end", "period_end must be after period_start")

        artifact_ids: set[str] = set()
        match_ids: set[str] = set()
        for artifact_index, artifact in enumerate(self.artifacts):
            path = f"artifacts[{artifact_index}]"
            if not artifact.artifact_external_id:
                result.add_error(f"{path}.artifact_external_id", "required field is missing")
            elif artifact.artifact_external_id in artifact_ids:
                result.add_error(
                    f"{path}.artifact_external_id",
                    "artifact_external_id must be unique within the batch",
                )
            artifact_ids.add(artifact.artifact_external_id)

            if artifact.artifact_type not in SUPPORTED_ARTIFACT_TYPES:
                result.add_error(
                    f"{path}.artifact_type",
                    f"unsupported artifact_type {artifact.artifact_type!r}",
                )
            if not artifact.sha256 or not _SHA256_RE.match(artifact.sha256):
                result.add_error(f"{path}.sha256", "sha256 must be 64 hex characters")
            if not artifact.match_external_id:
                result.add_error(f"{path}.match_external_id", "required field is missing")
            else:
                match_ids.add(artifact.match_external_id)

            if not artifact.participants:
                result.add_warning(
                    f"{path}.participants",
                    "no participants supplied; identity linking quality will be lower",
                )
            participant_ids: set[str] = set()
            for participant_index, participant in enumerate(artifact.participants):
                participant_path = f"{path}.participants[{participant_index}]"
                if not participant.external_user_id:
                    result.add_error(
                        f"{participant_path}.external_user_id",
                        "required field is missing",
                    )
                elif participant.external_user_id in participant_ids:
                    result.add_error(
                        f"{participant_path}.external_user_id",
                        "participant appears twice in the same artifact",
                    )
                participant_ids.add(participant.external_user_id)

        if len(match_ids) < len(self.artifacts):
            result.add_warning(
                "artifacts",
                "multiple artifacts may refer to the same match; ensure this is intended",
            )

        return result
