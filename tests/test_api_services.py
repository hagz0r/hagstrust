from __future__ import annotations

import unittest

from hagstrust.api import (
    AdapterCapabilitiesResponse,
    AdapterListingResponse,
    AdapterListingService,
    AdapterResponse,
    BatchPlanningService,
    BatchStatusResponse,
    BatchStatusService,
    EvidenceItemResponse,
    FeedbackService,
    FeedbackSubmitResponse,
    LinkedAccountCandidateResponse,
    LinkedCandidateService,
    LinkedCandidatesResponse,
)
from hagstrust.core.identity import AccountKey


VALID_SHA256 = "e" * 64


class ApiServiceTests(unittest.TestCase):
    def test_plan_batch_returns_runnable_response(self) -> None:
        service = BatchPlanningService()

        response = service.plan_batch(
            {
                "game_key": "cs2",
                "platform_key": "faceit",
                "batch_external_id": "week-1",
                "artifacts": [
                    {
                        "artifact_external_id": "demo-1",
                        "artifact_type": "demo",
                        "sha256": VALID_SHA256,
                        "match_external_id": "match-1",
                        "participants": [{"external_user_id": "player1"}],
                    }
                ],
            }
        )

        self.assertTrue(response.runnable)
        self.assertEqual(response.artifact_count, 1)
        self.assertEqual(response.steps[0].stage, "validate_manifest")

    def test_plan_batch_reports_missing_adapter(self) -> None:
        service = BatchPlanningService()

        response = service.plan_batch(
            {
                "game_key": "unknown_game",
                "platform_key": "test",
                "batch_external_id": "week-1",
                "artifacts": [],
            }
        )

        self.assertFalse(response.runnable)
        self.assertEqual(response.validation_errors[0].path, "game_key")

    def test_response_contracts_to_dict(self) -> None:
        source_account = AccountKey("tenant_demo", "cs2", "faceit", "player1")
        candidate_account = AccountKey(
            "tenant_demo",
            "cs2",
            "steam",
            "76561198000000001",
        )

        linked_response = LinkedCandidatesResponse(
            source_account=source_account,
            candidates=(
                LinkedAccountCandidateResponse(
                    source_account=source_account,
                    candidate_account=candidate_account,
                    similarity_score=0.9,
                    link_confidence=0.8,
                    evidence=(
                        EvidenceItemResponse(
                            kind="vector_similarity",
                            score=0.9,
                            description="close vectors",
                            metadata={"feature_version": "cs2.features.v1"},
                        ),
                    ),
                    model_version="sample.linker.v1",
                ),
            ),
            total_count=1,
            model_version="sample.linker.v1",
        )
        self.assertEqual(
            linked_response.to_dict()["candidates"][0]["candidate_account"],
            "tenant_demo:cs2:steam:76561198000000001",
        )

        status_response = BatchStatusResponse(
            batch_id="batch_sample_week_1",
            tenant_id="tenant_demo",
            game_key="cs2",
            platform_key="faceit",
            batch_external_id="week-1",
            status="processing",
            artifact_count=3,
            processed_artifact_count=2,
        )
        self.assertEqual(status_response.to_dict()["status"], "processing")

        feedback_response = FeedbackSubmitResponse(
            feedback_id="feedback-000001",
            status="accepted",
            decision="confirmed_link",
            source_account=source_account,
            candidate_account=candidate_account,
            note="confirmed by analyst",
        )
        self.assertEqual(feedback_response.to_dict()["decision"], "confirmed_link")

        adapter_listing = AdapterListingResponse(
            adapters=(
                AdapterResponse(
                    game_key="cs2",
                    adapter_version="cs2_adapter.v1",
                    capabilities=AdapterCapabilitiesResponse(
                        supports_batch_artifacts=True,
                        supports_lazy_fetch=False,
                        supported_artifact_types=("demo",),
                        emits_canonical_events=True,
                        emits_universal_traits=True,
                    ),
                ),
            )
        )
        self.assertEqual(adapter_listing.to_dict()["adapters"][0]["game_key"], "cs2")

    def test_linked_candidate_service_returns_sample_candidates(self) -> None:
        service = LinkedCandidateService()

        response = service.list_linked_candidates(
            tenant_id="tenant_demo",
            game_key="cs2",
            platform_key="faceit",
            external_user_id="player1",
            limit=1,
        )
        data = response.to_dict()

        self.assertEqual(data["total_count"], 2)
        self.assertEqual(len(data["candidates"]), 1)
        self.assertEqual(data["model_version"], "sample.linker.v1")
        self.assertTrue(data["metadata"]["truncated"])

    def test_batch_status_service_returns_sample_and_fallback(self) -> None:
        service = BatchStatusService()

        sample_response = service.get_batch_status("tenant_demo", "week-1")
        fallback_response = service.get_batch_status(
            "tenant_demo",
            "new-week",
            game_key="cs2",
            platform_key="faceit",
        )

        self.assertEqual(sample_response.status, "processing")
        self.assertEqual(sample_response.processed_artifact_count, 2)
        self.assertEqual(fallback_response.status, "created")
        self.assertEqual(fallback_response.game_key, "cs2")

    def test_feedback_service_accepts_link_feedback(self) -> None:
        service = FeedbackService()

        response = service.submit_feedback(
            {
                "decision": "confirmed_link",
                "source_account": {
                    "tenant_id": "tenant_demo",
                    "game_key": "cs2",
                    "platform_key": "faceit",
                    "external_user_id": "player1",
                },
                "candidate_account": {
                    "tenant_id": "tenant_demo",
                    "game_key": "cs2",
                    "platform_key": "steam",
                    "external_user_id": "76561198000000001",
                },
                "note": "same analyst-reviewed player",
                "metadata": {"reviewer": "qa"},
            }
        )

        self.assertEqual(response.feedback_id, "feedback-000001")
        self.assertEqual(response.status, "accepted")
        self.assertEqual(len(service.list_submissions()), 1)

    def test_adapter_listing_service_returns_registered_adapters(self) -> None:
        service = AdapterListingService()

        response = service.list_adapters()
        data = response.to_dict()

        self.assertEqual(data["count"], 1)
        self.assertEqual(data["adapters"][0]["game_key"], "cs2")
        self.assertEqual(
            data["adapters"][0]["capabilities"]["supported_artifact_types"],
            ["demo"],
        )


if __name__ == "__main__":
    unittest.main()
