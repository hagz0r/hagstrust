from __future__ import annotations

from hagstrust.adapters import AdapterRegistry
from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.api.contracts import BatchPlanResponse, WorkflowStepResponse
from hagstrust.core.manifest import BatchManifest
from hagstrust.core.validation import ValidationIssue, ValidationResult
from hagstrust.ingestion import build_batch_processing_plan


def create_default_adapter_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register(CS2Adapter())
    return registry


class BatchPlanningService:
    def __init__(self, adapter_registry: AdapterRegistry | None = None) -> None:
        self.adapter_registry = adapter_registry or create_default_adapter_registry()

    def plan_batch(self, manifest_payload: dict) -> BatchPlanResponse:
        manifest = BatchManifest.from_dict(manifest_payload)
        try:
            adapter = self.adapter_registry.get(manifest.game_key)
        except KeyError:
            validation = ValidationResult(
                issues=(
                    [
                        ValidationIssue(
                            path="game_key",
                            message=f"no adapter is registered for {manifest.game_key!r}",
                        )
                    ]
                )
            )
            return BatchPlanResponse(
                game_key=manifest.game_key,
                platform_key=manifest.platform_key,
                batch_external_id=manifest.batch_external_id,
                runnable=False,
                artifact_count=len(manifest.artifacts),
                steps=(),
                validation_errors=tuple(validation.errors),
                validation_warnings=tuple(validation.warnings),
            )

        plan = build_batch_processing_plan(manifest, adapter)
        return BatchPlanResponse(
            game_key=plan.game_key,
            platform_key=plan.platform_key,
            batch_external_id=plan.batch_external_id,
            runnable=plan.is_runnable,
            artifact_count=len(plan.artifacts),
            steps=tuple(
                WorkflowStepResponse(
                    stage=step.stage.value,
                    state=step.state.value,
                    reason=step.reason,
                )
                for step in plan.steps
            ),
            validation_errors=tuple(plan.validation.errors),
            validation_warnings=tuple(plan.validation.warnings),
        )
