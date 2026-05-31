from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from hagstrust.adapters.base import GameAdapter
from hagstrust.core.manifest import BatchManifest
from hagstrust.core.validation import ValidationResult


class ProcessingStage(StrEnum):
    VALIDATE_MANIFEST = "validate_manifest"
    STORE_ARTIFACTS = "store_artifacts"
    PARSE_CANONICAL = "parse_canonical"


class StepState(StrEnum):
    READY = "ready"
    BLOCKED = "blocked"
    PENDING = "pending"


@dataclass(frozen=True, slots=True)
class PlannedArtifact:
    artifact_external_id: str
    artifact_type: str
    match_external_id: str
    participant_count: int


@dataclass(frozen=True, slots=True)
class WorkflowStep:
    stage: ProcessingStage
    state: StepState
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class BatchProcessingPlan:
    game_key: str
    platform_key: str
    batch_external_id: str
    validation: ValidationResult
    artifacts: tuple[PlannedArtifact, ...]
    steps: tuple[WorkflowStep, ...]

    @property
    def is_runnable(self) -> bool:
        return self.validation.ok


def build_batch_processing_plan(
    manifest: BatchManifest, adapter: GameAdapter
) -> BatchProcessingPlan:
    validation = adapter.validate_manifest(manifest)
    artifacts = tuple(
        PlannedArtifact(
            artifact_external_id=artifact.artifact_external_id,
            artifact_type=artifact.artifact_type,
            match_external_id=artifact.match_external_id,
            participant_count=len(artifact.participants),
        )
        for artifact in manifest.artifacts
    )

    if validation.ok:
        steps = (
            WorkflowStep(ProcessingStage.VALIDATE_MANIFEST, StepState.READY),
            WorkflowStep(ProcessingStage.STORE_ARTIFACTS, StepState.PENDING),
            WorkflowStep(ProcessingStage.PARSE_CANONICAL, StepState.PENDING),
        )
    else:
        reason = "manifest validation failed"
        steps = (
            WorkflowStep(ProcessingStage.VALIDATE_MANIFEST, StepState.BLOCKED, reason),
            WorkflowStep(ProcessingStage.STORE_ARTIFACTS, StepState.BLOCKED, reason),
            WorkflowStep(ProcessingStage.PARSE_CANONICAL, StepState.BLOCKED, reason),
        )

    return BatchProcessingPlan(
        game_key=manifest.game_key,
        platform_key=manifest.platform_key,
        batch_external_id=manifest.batch_external_id,
        validation=validation,
        artifacts=artifacts,
        steps=steps,
    )
