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
FeedbackDecision = Literal[
    "confirmed_link",
    "false_positive",
    "ignored",
    "escalated",
]
FeedbackStatus = Literal["accepted"]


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
class EvidenceItemResponse:
    kind: str
    score: float
    description: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "score": self.score,
            "description": self.description,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class LinkedAccountCandidateResponse:
    source_account: AccountKey
    candidate_account: AccountKey
    similarity_score: float
    link_confidence: float
    evidence: tuple[EvidenceItemResponse, ...]
    model_version: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_account": self.source_account.stable_key(),
            "candidate_account": self.candidate_account.stable_key(),
            "similarity_score": self.similarity_score,
            "link_confidence": self.link_confidence,
            "evidence": [item.to_dict() for item in self.evidence],
            "model_version": self.model_version,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class LinkedCandidatesResponse:
    source_account: AccountKey
    candidates: tuple[LinkedAccountCandidateResponse, ...]
    total_count: int
    model_version: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_account": self.source_account.stable_key(),
            "candidates": [candidate.to_dict() for candidate in self.candidates],
            "total_count": self.total_count,
            "model_version": self.model_version,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class RankPlacementResponse:
    account: AccountKey
    target_game_key: str
    recommended_bucket: str
    rank_confidence: float
    evidence: tuple[EvidenceItemResponse, ...]
    model_version: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "account": self.account.stable_key(),
            "target_game_key": self.target_game_key,
            "recommended_bucket": self.recommended_bucket,
            "rank_confidence": self.rank_confidence,
            "evidence": [item.to_dict() for item in self.evidence],
            "model_version": self.model_version,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class FeedbackSubmitResponse:
    feedback_id: str
    status: FeedbackStatus
    decision: FeedbackDecision
    source_account: AccountKey
    candidate_account: AccountKey
    note: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "feedback_id": self.feedback_id,
            "status": self.status,
            "decision": self.decision,
            "source_account": self.source_account.stable_key(),
            "candidate_account": self.candidate_account.stable_key(),
            "note": self.note,
            "metadata": self.metadata,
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
