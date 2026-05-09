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
