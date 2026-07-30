from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from hagstrust.core.identity import AccountKey
from hagstrust.core.validation import ValidationIssue

BatchStatus = Literal[
    "created",
    "uploading",
    "queued",
    "processing",
    "completed",
    "failed",
]


@dataclass(frozen=True, slots=True)
class WorkflowStepResponse:
    stage: str
    state: str
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "state": self.state,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class BatchPlanResponse:
    game_key: str
    platform_key: str
    batch_external_id: str
    runnable: bool
    artifact_count: int
    steps: tuple[WorkflowStepResponse, ...]
    validation_errors: tuple[ValidationIssue, ...] = ()
    validation_warnings: tuple[ValidationIssue, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "game_key": self.game_key,
            "platform_key": self.platform_key,
            "batch_external_id": self.batch_external_id,
            "runnable": self.runnable,
            "artifact_count": self.artifact_count,
            "steps": [step.to_dict() for step in self.steps],
            "validation_errors": [
                {
                    "path": issue.path,
                    "message": issue.message,
                    "severity": issue.severity,
                }
                for issue in self.validation_errors
            ],
            "validation_warnings": [
                {
                    "path": issue.path,
                    "message": issue.message,
                    "severity": issue.severity,
                }
                for issue in self.validation_warnings
            ],
        }


@dataclass(frozen=True, slots=True)
class BatchStatusResponse:
    batch_id: str
    tenant_id: str
    game_key: str
    platform_key: str
    batch_external_id: str
    status: BatchStatus
    artifact_count: int
    processed_artifact_count: int = 0
    error_count: int = 0
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "tenant_id": self.tenant_id,
            "game_key": self.game_key,
            "platform_key": self.platform_key,
            "batch_external_id": self.batch_external_id,
            "status": self.status,
            "artifact_count": self.artifact_count,
            "processed_artifact_count": self.processed_artifact_count,
            "error_count": self.error_count,
            "errors": list(self.errors),
        }


@dataclass(frozen=True, slots=True)
class AdapterCapabilitiesResponse:
    supports_batch_artifacts: bool
    supports_lazy_fetch: bool
    supported_artifact_types: tuple[str, ...]
    emits_canonical_events: bool
    emits_universal_traits: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "supports_batch_artifacts": self.supports_batch_artifacts,
            "supports_lazy_fetch": self.supports_lazy_fetch,
            "supported_artifact_types": list(self.supported_artifact_types),
            "emits_canonical_events": self.emits_canonical_events,
            "emits_universal_traits": self.emits_universal_traits,
        }


@dataclass(frozen=True, slots=True)
class AdapterResponse:
    game_key: str
    adapter_version: str
    capabilities: AdapterCapabilitiesResponse
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "game_key": self.game_key,
            "adapter_version": self.adapter_version,
            "capabilities": self.capabilities.to_dict(),
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class AdapterListingResponse:
    adapters: tuple[AdapterResponse, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapters": [adapter.to_dict() for adapter in self.adapters],
            "count": len(self.adapters),
        }
