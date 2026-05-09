from __future__ import annotations

import unittest

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.core.manifest import BatchManifest
from hagstrust.ingestion import ProcessingStage, StepState, build_batch_processing_plan


VALID_SHA256 = "c" * 64


class IngestionContractTests(unittest.TestCase):
    def test_valid_manifest_creates_runnable_plan(self) -> None:
        manifest = BatchManifest.from_dict(
            {
                "game_key": "cs2",
                "platform_key": "faceit",
                "batch_external_id": "batch-1",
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

        plan = build_batch_processing_plan(manifest, CS2Adapter())

        self.assertTrue(plan.is_runnable)
        self.assertEqual(plan.artifacts[0].participant_count, 1)
        self.assertEqual(plan.steps[0].stage, ProcessingStage.VALIDATE_MANIFEST)
        self.assertEqual(plan.steps[0].state, StepState.READY)

    def test_invalid_manifest_blocks_all_steps(self) -> None:
        manifest = BatchManifest.from_dict(
            {
                "game_key": "cs2",
                "platform_key": "faceit",
                "batch_external_id": "batch-1",
                "artifacts": [
                    {
                        "artifact_external_id": "demo-1",
                        "artifact_type": "bad",
                        "sha256": "bad",
                        "match_external_id": "match-1",
                    }
                ],
            }
        )

        plan = build_batch_processing_plan(manifest, CS2Adapter())

        self.assertFalse(plan.is_runnable)
        self.assertTrue(all(step.state == StepState.BLOCKED for step in plan.steps))


if __name__ == "__main__":
    unittest.main()
