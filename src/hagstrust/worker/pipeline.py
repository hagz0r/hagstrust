from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Mapping, Protocol

from hagstrust.adapters.base import GameAdapter, RawArtifact
from hagstrust.core.canonical import CanonicalMatchBundle
from hagstrust.core.features import FeatureSet, FingerprintVector
from hagstrust.core.manifest import BatchArtifact, BatchManifest
from hagstrust.core.validation import ValidationIssue, ValidationResult
from hagstrust.features import build_fingerprints
from hagstrust.vector import VectorPoint, vector_point_from_fingerprint


ArtifactPathMap = Mapping[str, str | Path]


class WorkflowStage(StrEnum):
    VALIDATE = "validate"
    PARSE = "parse"
    EXTRACT_FEATURES = "extract_features"
    BUILD_FINGERPRINTS = "build_fingerprints"
    BUILD_VECTOR_POINTS = "build_vector_points"


class StageState(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class WorkflowError:
    stage: WorkflowStage
    message: str
    path: str | None = None
    artifact_external_id: str | None = None
    exception_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage.value,
            "message": self.message,
            "path": self.path,
            "artifact_external_id": self.artifact_external_id,
            "exception_type": self.exception_type,
        }


@dataclass(frozen=True, slots=True)
class StageResult:
    stage: WorkflowStage
    state: StageState
    count: int = 0
    reason: str | None = None
    errors: tuple[WorkflowError, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage.value,
            "state": self.state.value,
            "count": self.count,
            "reason": self.reason,
            "errors": [error.to_dict() for error in self.errors],
        }


@dataclass(frozen=True, slots=True)
class WorkflowCounts:
    artifacts: int = 0
    parsed_bundles: int = 0
    feature_sets: int = 0
    fingerprints: int = 0
    vector_points: int = 0
    errors: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "artifacts": self.artifacts,
            "parsed_bundles": self.parsed_bundles,
            "feature_sets": self.feature_sets,
            "fingerprints": self.fingerprints,
            "vector_points": self.vector_points,
            "errors": self.errors,
        }


@dataclass(frozen=True, slots=True)
class BatchWorkflowResult:
    game_key: str
    platform_key: str
    batch_external_id: str
    ok: bool
    validation: ValidationResult
    counts: WorkflowCounts
    stages: tuple[StageResult, ...]
    errors: tuple[WorkflowError, ...]
    canonical_bundles: tuple[CanonicalMatchBundle, ...] = ()
    feature_sets: tuple[FeatureSet, ...] = ()
    fingerprints: tuple[FingerprintVector, ...] = ()
    vector_points: tuple[VectorPoint, ...] = ()

    def stage(self, stage: WorkflowStage) -> StageResult:
        for item in self.stages:
            if item.stage == stage:
                return item
        raise KeyError(stage)

    def to_dict(self) -> dict[str, Any]:
        return {
            "game_key": self.game_key,
            "platform_key": self.platform_key,
            "batch_external_id": self.batch_external_id,
            "ok": self.ok,
            "counts": self.counts.to_dict(),
            "stages": [stage.to_dict() for stage in self.stages],
            "errors": [error.to_dict() for error in self.errors],
            "validation_errors": [
                _validation_issue_to_dict(issue) for issue in self.validation.errors
            ],
            "validation_warnings": [
                _validation_issue_to_dict(issue) for issue in self.validation.warnings
            ],
            "vector_point_ids": [point.id for point in self.vector_points],
        }


class RawArtifactFactory(Protocol):
    def build(
        self,
        manifest: BatchManifest,
        artifact: BatchArtifact,
        local_path: Path,
    ) -> RawArtifact:
        ...


class FingerprintBuilder(Protocol):
    def build(
        self,
        adapter: GameAdapter,
        feature_sets: list[FeatureSet],
    ) -> list[FingerprintVector]:
        ...


class VectorPointBuilder(Protocol):
    def build(self, fingerprints: list[FingerprintVector]) -> list[VectorPoint]:
        ...


@dataclass(frozen=True, slots=True)
class DefaultRawArtifactFactory:
    default_tenant_id: str | None = None

    def build(
        self,
        manifest: BatchManifest,
        artifact: BatchArtifact,
        local_path: Path,
    ) -> RawArtifact:
        tenant_id = _tenant_id_for_manifest(manifest, self.default_tenant_id)
        metadata = {
            **artifact.metadata,
            "batch_external_id": manifest.batch_external_id,
        }
        if artifact.started_at is not None:
            metadata["started_at"] = artifact.started_at
        return RawArtifact(
            tenant_id=tenant_id,
            game_key=manifest.game_key,
            platform_key=manifest.platform_key,
            artifact_external_id=artifact.artifact_external_id,
            artifact_type=artifact.artifact_type,
            match_external_id=artifact.match_external_id,
            local_path=local_path,
            sha256=artifact.sha256,
            metadata=metadata,
        )


class DefaultFingerprintBuilder:
    def build(
        self,
        adapter: GameAdapter,
        feature_sets: list[FeatureSet],
    ) -> list[FingerprintVector]:
        return build_fingerprints(adapter, feature_sets)


class DefaultVectorPointBuilder:
    def build(self, fingerprints: list[FingerprintVector]) -> list[VectorPoint]:
        return [vector_point_from_fingerprint(item) for item in fingerprints]


class BatchWorkflowService:
    def __init__(
        self,
        adapter: GameAdapter,
        raw_artifact_factory: RawArtifactFactory | None = None,
        fingerprint_builder: FingerprintBuilder | None = None,
        vector_point_builder: VectorPointBuilder | None = None,
    ) -> None:
        self.adapter = adapter
        self.raw_artifact_factory = raw_artifact_factory or DefaultRawArtifactFactory()
        self.fingerprint_builder = fingerprint_builder or DefaultFingerprintBuilder()
        self.vector_point_builder = vector_point_builder or DefaultVectorPointBuilder()

    def run(
        self,
        manifest: BatchManifest,
        artifact_paths: ArtifactPathMap,
    ) -> BatchWorkflowResult:
        stages: list[StageResult] = []
        workflow_errors: list[WorkflowError] = []
        validation = self._validate(manifest, artifact_paths)
        validation_errors = tuple(
            _workflow_error_from_validation_issue(issue)
            for issue in validation.errors
        )
        workflow_errors.extend(validation_errors)

        if not validation.ok:
            stages.append(
                StageResult(
                    stage=WorkflowStage.VALIDATE,
                    state=StageState.FAILED,
                    count=len(manifest.artifacts),
                    reason="manifest or artifact path validation failed",
                    errors=validation_errors,
                )
            )
            stages.extend(_skipped_stages_after(WorkflowStage.VALIDATE))
            return self._result(
                manifest=manifest,
                validation=validation,
                stages=stages,
                errors=workflow_errors,
            )

        stages.append(
            StageResult(
                stage=WorkflowStage.VALIDATE,
                state=StageState.COMPLETED,
                count=len(manifest.artifacts),
            )
        )

        canonical_bundles: list[CanonicalMatchBundle] = []
        try:
            for artifact in manifest.artifacts:
                local_path = Path(artifact_paths[artifact.artifact_external_id])
                raw_artifact = self.raw_artifact_factory.build(
                    manifest,
                    artifact,
                    local_path,
                )
                canonical_bundles.append(self.adapter.parse_artifact(raw_artifact))
        except Exception as err:
            workflow_error = _workflow_error_from_exception(
                WorkflowStage.PARSE,
                err,
                artifact.artifact_external_id,
            )
            workflow_errors.append(workflow_error)
            stages.append(
                StageResult(
                    stage=WorkflowStage.PARSE,
                    state=StageState.FAILED,
                    count=len(canonical_bundles),
                    reason="artifact parsing failed",
                    errors=(workflow_error,),
                )
            )
            stages.extend(_skipped_stages_after(WorkflowStage.PARSE))
            return self._result(
                manifest=manifest,
                validation=validation,
                stages=stages,
                errors=workflow_errors,
                canonical_bundles=canonical_bundles,
            )

        stages.append(
            StageResult(
                stage=WorkflowStage.PARSE,
                state=StageState.COMPLETED,
                count=len(canonical_bundles),
            )
        )

        feature_sets: list[FeatureSet] = []
        try:
            for bundle in canonical_bundles:
                feature_sets.extend(self.adapter.extract_features(bundle))
        except Exception as err:
            workflow_error = _workflow_error_from_exception(
                WorkflowStage.EXTRACT_FEATURES,
                err,
            )
            workflow_errors.append(workflow_error)
            stages.append(
                StageResult(
                    stage=WorkflowStage.EXTRACT_FEATURES,
                    state=StageState.FAILED,
                    count=len(feature_sets),
                    reason="feature extraction failed",
                    errors=(workflow_error,),
                )
            )
            stages.extend(_skipped_stages_after(WorkflowStage.EXTRACT_FEATURES))
            return self._result(
                manifest=manifest,
                validation=validation,
                stages=stages,
                errors=workflow_errors,
                canonical_bundles=canonical_bundles,
                feature_sets=feature_sets,
            )

        stages.append(
            StageResult(
                stage=WorkflowStage.EXTRACT_FEATURES,
                state=StageState.COMPLETED,
                count=len(feature_sets),
            )
        )

        fingerprints: list[FingerprintVector] = []
        try:
            fingerprints = self.fingerprint_builder.build(self.adapter, feature_sets)
        except Exception as err:
            workflow_error = _workflow_error_from_exception(
                WorkflowStage.BUILD_FINGERPRINTS,
                err,
            )
            workflow_errors.append(workflow_error)
            stages.append(
                StageResult(
                    stage=WorkflowStage.BUILD_FINGERPRINTS,
                    state=StageState.FAILED,
                    count=0,
                    reason="fingerprint building failed",
                    errors=(workflow_error,),
                )
            )
            stages.extend(_skipped_stages_after(WorkflowStage.BUILD_FINGERPRINTS))
            return self._result(
                manifest=manifest,
                validation=validation,
                stages=stages,
                errors=workflow_errors,
                canonical_bundles=canonical_bundles,
                feature_sets=feature_sets,
            )

        stages.append(
            StageResult(
                stage=WorkflowStage.BUILD_FINGERPRINTS,
                state=StageState.COMPLETED,
                count=len(fingerprints),
            )
        )

        vector_points: list[VectorPoint] = []
        try:
            vector_points = self.vector_point_builder.build(fingerprints)
        except Exception as err:
            workflow_error = _workflow_error_from_exception(
                WorkflowStage.BUILD_VECTOR_POINTS,
                err,
            )
            workflow_errors.append(workflow_error)
            stages.append(
                StageResult(
                    stage=WorkflowStage.BUILD_VECTOR_POINTS,
                    state=StageState.FAILED,
                    count=0,
                    reason="vector point building failed",
                    errors=(workflow_error,),
                )
            )
            return self._result(
                manifest=manifest,
                validation=validation,
                stages=stages,
                errors=workflow_errors,
                canonical_bundles=canonical_bundles,
                feature_sets=feature_sets,
                fingerprints=fingerprints,
            )

        stages.append(
            StageResult(
                stage=WorkflowStage.BUILD_VECTOR_POINTS,
                state=StageState.COMPLETED,
                count=len(vector_points),
            )
        )
        return self._result(
            manifest=manifest,
            validation=validation,
            stages=stages,
            errors=workflow_errors,
            canonical_bundles=canonical_bundles,
            feature_sets=feature_sets,
            fingerprints=fingerprints,
            vector_points=vector_points,
        )

    def _validate(
        self,
        manifest: BatchManifest,
        artifact_paths: ArtifactPathMap,
    ) -> ValidationResult:
        validation = ValidationResult()
        _merge_validation_unique(validation, manifest.validate())
        _merge_validation_unique(validation, self.adapter.validate_manifest(manifest))
        for artifact in manifest.artifacts:
            if not artifact.artifact_external_id:
                continue
            if artifact.artifact_external_id not in artifact_paths:
                validation.add_error(
                    f"artifact_paths.{artifact.artifact_external_id}",
                    "local artifact path is required",
                )
                continue
            raw_path = artifact_paths[artifact.artifact_external_id]
            if isinstance(raw_path, str) and not raw_path.strip():
                validation.add_error(
                    f"artifact_paths.{artifact.artifact_external_id}",
                    "local artifact path must not be blank",
                )
            elif isinstance(raw_path, Path) and str(raw_path) == ".":
                validation.add_warning(
                    f"artifact_paths.{artifact.artifact_external_id}",
                    "local artifact path resolves to the current directory",
                )
        return validation

    def _result(
        self,
        manifest: BatchManifest,
        validation: ValidationResult,
        stages: list[StageResult],
        errors: list[WorkflowError],
        canonical_bundles: list[CanonicalMatchBundle] | None = None,
        feature_sets: list[FeatureSet] | None = None,
        fingerprints: list[FingerprintVector] | None = None,
        vector_points: list[VectorPoint] | None = None,
    ) -> BatchWorkflowResult:
        canonical_bundles = canonical_bundles or []
        feature_sets = feature_sets or []
        fingerprints = fingerprints or []
        vector_points = vector_points or []
        counts = WorkflowCounts(
            artifacts=len(manifest.artifacts),
            parsed_bundles=len(canonical_bundles),
            feature_sets=len(feature_sets),
            fingerprints=len(fingerprints),
            vector_points=len(vector_points),
            errors=len(errors),
        )
        return BatchWorkflowResult(
            game_key=manifest.game_key,
            platform_key=manifest.platform_key,
            batch_external_id=manifest.batch_external_id,
            ok=not errors and all(stage.state == StageState.COMPLETED for stage in stages),
            validation=validation,
            counts=counts,
            stages=tuple(stages),
            errors=tuple(errors),
            canonical_bundles=tuple(canonical_bundles),
            feature_sets=tuple(feature_sets),
            fingerprints=tuple(fingerprints),
            vector_points=tuple(vector_points),
        )


_ORDERED_STAGES = (
    WorkflowStage.VALIDATE,
    WorkflowStage.PARSE,
    WorkflowStage.EXTRACT_FEATURES,
    WorkflowStage.BUILD_FINGERPRINTS,
    WorkflowStage.BUILD_VECTOR_POINTS,
)


def _skipped_stages_after(stage: WorkflowStage) -> tuple[StageResult, ...]:
    index = _ORDERED_STAGES.index(stage)
    return tuple(
        StageResult(
            stage=item,
            state=StageState.SKIPPED,
            reason=f"blocked by {stage.value}",
        )
        for item in _ORDERED_STAGES[index + 1 :]
    )


def _tenant_id_for_manifest(
    manifest: BatchManifest,
    default_tenant_id: str | None,
) -> str:
    tenant_id = manifest.metadata.get("tenant_id") or default_tenant_id
    if tenant_id is None:
        tenant_id = manifest.platform_key
    return str(tenant_id)


def _workflow_error_from_validation_issue(issue: ValidationIssue) -> WorkflowError:
    return WorkflowError(
        stage=WorkflowStage.VALIDATE,
        path=issue.path,
        message=issue.message,
    )


def _merge_validation_unique(
    target: ValidationResult,
    source: ValidationResult,
) -> None:
    existing = {
        (issue.path, issue.message, issue.severity)
        for issue in target.issues
    }
    for issue in source.issues:
        key = (issue.path, issue.message, issue.severity)
        if key not in existing:
            target.issues.append(issue)
            existing.add(key)


def _workflow_error_from_exception(
    stage: WorkflowStage,
    err: Exception,
    artifact_external_id: str | None = None,
) -> WorkflowError:
    return WorkflowError(
        stage=stage,
        message=str(err) or err.__class__.__name__,
        artifact_external_id=artifact_external_id,
        exception_type=err.__class__.__name__,
    )


def _validation_issue_to_dict(issue: ValidationIssue) -> dict[str, str]:
    return {
        "path": issue.path,
        "message": issue.message,
        "severity": issue.severity,
    }
