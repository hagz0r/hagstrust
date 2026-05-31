from __future__ import annotations

from typing import Iterable

from hagstrust.adapters import AdapterRegistry
from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.api.contracts import (
    AdapterCapabilitiesResponse,
    AdapterListingResponse,
    AdapterResponse,
    BatchPlanResponse,
    BatchStatusResponse,
    WorkflowStepResponse,
)
from hagstrust.core.manifest import BatchManifest
from hagstrust.core.validation import ValidationIssue, ValidationResult
from hagstrust.ingestion import build_batch_processing_plan


def create_default_adapter_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register(CS2Adapter())
    return registry


def _sample_batch_statuses() -> tuple[BatchStatusResponse, ...]:
    return (
        BatchStatusResponse(
            batch_id="batch_sample_week_1",
            tenant_id="tenant_demo",
            game_key="cs2",
            platform_key="faceit",
            batch_external_id="week-1",
            status="processing",
            artifact_count=3,
            processed_artifact_count=2,
        ),
    )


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


class BatchStatusService:
    def __init__(
        self,
        statuses: Iterable[BatchStatusResponse] | None = None,
    ) -> None:
        self._statuses = tuple(
            statuses if statuses is not None else _sample_batch_statuses()
        )

    def get_batch_status(
        self,
        tenant_id: str,
        batch_external_id: str,
        *,
        game_key: str | None = None,
        platform_key: str | None = None,
    ) -> BatchStatusResponse:
        for status in self._statuses:
            if status.tenant_id == tenant_id and (
                status.batch_external_id == batch_external_id
                or status.batch_id == batch_external_id
            ):
                return status

        return BatchStatusResponse(
            batch_id=f"batch_{tenant_id}_{batch_external_id}",
            tenant_id=tenant_id,
            game_key=game_key or "unknown",
            platform_key=platform_key or "unknown",
            batch_external_id=batch_external_id,
            status="created",
            artifact_count=0,
        )


class AdapterListingService:
    def __init__(self, adapter_registry: AdapterRegistry | None = None) -> None:
        self.adapter_registry = adapter_registry or create_default_adapter_registry()

    def list_adapters(self) -> AdapterListingResponse:
        adapters: list[AdapterResponse] = []
        for game_key in self.adapter_registry.list_game_keys():
            adapter = self.adapter_registry.get(game_key)
            capabilities = adapter.capabilities
            adapters.append(
                AdapterResponse(
                    game_key=adapter.game_key,
                    adapter_version=adapter.adapter_version,
                    capabilities=AdapterCapabilitiesResponse(
                        supports_batch_artifacts=capabilities.supports_batch_artifacts,
                        supports_lazy_fetch=capabilities.supports_lazy_fetch,
                        supported_artifact_types=tuple(
                            capabilities.supported_artifact_types
                        ),
                        emits_canonical_events=capabilities.emits_canonical_events,
                        emits_universal_traits=capabilities.emits_universal_traits,
                    ),
                    metadata={"source": "registry"},
                )
            )
        return AdapterListingResponse(adapters=tuple(adapters))
