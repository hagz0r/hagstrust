from __future__ import annotations

from typing import Any, Iterable

from hagstrust.adapters import AdapterRegistry
from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.api.contracts import (
    AdapterCapabilitiesResponse,
    AdapterListingResponse,
    AdapterResponse,
    BatchPlanResponse,
    BatchStatusResponse,
    EvidenceItemResponse,
    FeedbackSubmitResponse,
    LinkedAccountCandidateResponse,
    LinkedCandidatesResponse,
    WorkflowStepResponse,
)
from hagstrust.core.identity import AccountKey, AccountLinkCandidate, LinkEvidence
from hagstrust.core.manifest import BatchManifest
from hagstrust.core.validation import ValidationIssue, ValidationResult
from hagstrust.ingestion import build_batch_processing_plan

_FEEDBACK_DECISIONS = {
    "confirmed_link",
    "false_positive",
    "ignored",
    "escalated",
}


def create_default_adapter_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register(CS2Adapter())
    return registry


def _evidence_response(evidence: LinkEvidence) -> EvidenceItemResponse:
    return EvidenceItemResponse(
        kind=evidence.kind,
        score=evidence.score,
        description=evidence.description,
        metadata=dict(evidence.metadata),
    )


def _candidate_response(
    candidate: AccountLinkCandidate,
) -> LinkedAccountCandidateResponse:
    return LinkedAccountCandidateResponse(
        source_account=candidate.source_account,
        candidate_account=candidate.candidate_account,
        similarity_score=candidate.similarity_score,
        link_confidence=candidate.link_confidence,
        evidence=tuple(_evidence_response(item) for item in candidate.evidence),
        model_version=candidate.model_version,
        metadata=dict(candidate.metadata),
    )


def _sample_link_candidates() -> tuple[AccountLinkCandidate, ...]:
    source = AccountKey(
        tenant_id="tenant_demo",
        game_key="cs2",
        platform_key="faceit",
        external_user_id="player1",
    )
    return (
        AccountLinkCandidate(
            source_account=source,
            candidate_account=AccountKey(
                tenant_id="tenant_demo",
                game_key="cs2",
                platform_key="steam",
                external_user_id="76561198000000001",
            ),
            similarity_score=0.94,
            link_confidence=0.88,
            evidence=(
                LinkEvidence(
                    kind="vector_similarity",
                    score=0.94,
                    description="Behavioral fingerprints are close in sample data",
                    metadata={"feature_version": "cs2.features.v1"},
                ),
                LinkEvidence(
                    kind="sample_count",
                    score=0.8,
                    description="Both profiles have enough matches for demo confidence",
                    metadata={"source_sample_count": 12, "candidate_sample_count": 10},
                ),
            ),
            model_version="sample.linker.v1",
            metadata={"source": "sample"},
        ),
        AccountLinkCandidate(
            source_account=source,
            candidate_account=AccountKey(
                tenant_id="tenant_partner",
                game_key="cs2",
                platform_key="faceit",
                external_user_id="player-one-alt",
            ),
            similarity_score=0.86,
            link_confidence=0.72,
            evidence=(
                LinkEvidence(
                    kind="vector_similarity",
                    score=0.86,
                    description="Nearest-neighbor sample candidate across tenants",
                ),
                LinkEvidence(
                    kind="cross_tenant_penalty",
                    score=0.05,
                    description="Cross-tenant matches require opt-in network policy",
                ),
            ),
            model_version="sample.linker.v1",
            metadata={"source": "sample", "network_scope": "global_opt_in"},
        ),
    )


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


def _account_key_from_payload(data: Any, *, field_name: str) -> AccountKey:
    if not isinstance(data, dict):
        raise ValueError(f"{field_name} must be an account object")

    values: dict[str, str] = {}
    for key in ("tenant_id", "game_key", "platform_key", "external_user_id"):
        value = data.get(key)
        text = str(value).strip() if value is not None else ""
        if not text:
            raise ValueError(f"{field_name}.{key} is required")
        values[key] = text

    return AccountKey(
        tenant_id=values["tenant_id"],
        game_key=values["game_key"],
        platform_key=values["platform_key"],
        external_user_id=values["external_user_id"],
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


class LinkedCandidateService:
    def __init__(
        self,
        candidates: Iterable[AccountLinkCandidate] | None = None,
    ) -> None:
        self._candidates = tuple(
            candidates if candidates is not None else _sample_link_candidates()
        )

    def list_linked_candidates(
        self,
        tenant_id: str,
        game_key: str,
        platform_key: str,
        external_user_id: str,
        limit: int = 10,
    ) -> LinkedCandidatesResponse:
        source_account = AccountKey(
            tenant_id=tenant_id,
            game_key=game_key,
            platform_key=platform_key,
            external_user_id=external_user_id,
        )
        matches = sorted(
            (
                candidate
                for candidate in self._candidates
                if candidate.source_account == source_account
            ),
            key=lambda candidate: candidate.link_confidence,
            reverse=True,
        )
        safe_limit = max(0, int(limit))
        visible_matches = matches[:safe_limit]
        model_version = visible_matches[0].model_version if visible_matches else "none"

        return LinkedCandidatesResponse(
            source_account=source_account,
            candidates=tuple(_candidate_response(candidate) for candidate in visible_matches),
            total_count=len(matches),
            model_version=model_version,
            metadata={"source": "memory", "truncated": len(matches) > safe_limit},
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


class FeedbackService:
    def __init__(self) -> None:
        self._submissions: list[FeedbackSubmitResponse] = []

    def submit_feedback(self, payload: dict[str, Any]) -> FeedbackSubmitResponse:
        source_account = _account_key_from_payload(
            payload.get("source_account"),
            field_name="source_account",
        )
        candidate_account = _account_key_from_payload(
            payload.get("candidate_account"),
            field_name="candidate_account",
        )
        decision = str(payload.get("decision") or "").strip()
        if decision not in _FEEDBACK_DECISIONS:
            valid = ", ".join(sorted(_FEEDBACK_DECISIONS))
            raise ValueError(f"decision must be one of: {valid}")

        note_value = payload.get("note")
        note = str(note_value).strip() if note_value is not None else None
        metadata = dict(payload.get("metadata") or {})
        feedback_id = str(
            payload.get("feedback_id") or f"feedback-{len(self._submissions) + 1:06d}"
        )
        response = FeedbackSubmitResponse(
            feedback_id=feedback_id,
            status="accepted",
            decision=decision,
            source_account=source_account,
            candidate_account=candidate_account,
            note=note,
            metadata=metadata,
        )
        self._submissions.append(response)
        return response

    def list_submissions(self) -> tuple[FeedbackSubmitResponse, ...]:
        return tuple(self._submissions)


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
