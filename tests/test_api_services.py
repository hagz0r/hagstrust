from __future__ import annotations

import unittest

from hagstrust.api import BatchPlanningService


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


if __name__ == "__main__":
    unittest.main()
