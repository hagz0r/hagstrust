from __future__ import annotations

import unittest
from pathlib import Path

from hagstrust.adapters.base import AdapterCapabilities, RawArtifact
from hagstrust.core.canonical import CanonicalMatchBundle, CanonicalParticipant
from hagstrust.core.features import FeatureScope, FeatureSet, FingerprintVector
from hagstrust.core.manifest import BatchManifest
from hagstrust.core.validation import ValidationResult
from hagstrust.worker import BatchWorkflowService, StageState, WorkflowStage


VALID_SHA256 = "d" * 64


class SyntheticAdapter:
    adapter_version = "synthetic.v1"
    game_key = "synthetic"
    capabilities = AdapterCapabilities(
        supports_batch_artifacts=True,
        supports_lazy_fetch=False,
        supported_artifact_types=("demo",),
        emits_canonical_events=True,
        emits_universal_traits=False,
    )

    def __init__(self, reject_manifest: bool = False) -> None:
        self.reject_manifest = reject_manifest
        self.parsed_paths: list[Path] = []

    def validate_manifest(self, manifest: BatchManifest) -> ValidationResult:
        result = manifest.validate()
        if self.reject_manifest:
            result.add_error("synthetic", "forced validation failure")
        if manifest.game_key != self.game_key:
            result.add_error("game_key", "SyntheticAdapter only accepts synthetic")
        return result

    def parse_artifact(self, artifact: RawArtifact) -> CanonicalMatchBundle:
        self.parsed_paths.append(artifact.local_path)
        return CanonicalMatchBundle(
            tenant_id=artifact.tenant_id,
            game_key=artifact.game_key,
            platform_key=artifact.platform_key,
            match_external_id=artifact.match_external_id,
            participants=(
                CanonicalParticipant(
                    tenant_id=artifact.tenant_id,
                    game_key=artifact.game_key,
                    platform_key=artifact.platform_key,
                    match_external_id=artifact.match_external_id,
                    external_user_id="player-1",
                ),
            ),
            events=(),
            source_artifact_ids=(artifact.artifact_external_id,),
            adapter_version=self.adapter_version,
            completeness_score=1.0,
        )

    def extract_features(self, bundle: CanonicalMatchBundle) -> list[FeatureSet]:
        return [
            FeatureSet(
                tenant_id=bundle.tenant_id,
                game_key=bundle.game_key,
                platform_key=bundle.platform_key,
                external_user_id=participant.external_user_id,
                feature_version="synthetic_features:v1",
                scope=FeatureScope.PLAYER_MATCH,
                values={"score": 1.0},
                match_external_id=bundle.match_external_id,
                completeness_score=bundle.completeness_score,
                sample_count=1,
            )
            for participant in bundle.participants
        ]

    def build_game_fingerprint(self, features: list[FeatureSet]) -> FingerprintVector:
        first = features[0]
        return FingerprintVector(
            tenant_id=first.tenant_id,
            game_key=first.game_key,
            platform_key=first.platform_key,
            external_user_id=first.external_user_id,
            feature_version=first.feature_version,
            vector=(float(first.values["score"]),),
            sample_count=sum(item.sample_count for item in features),
            completeness_score=min(item.completeness_score for item in features),
        )

    def map_to_universal_traits(self, features: list[FeatureSet]) -> FingerprintVector:
        raise AssertionError("synthetic adapter does not emit universal traits")


def synthetic_manifest() -> BatchManifest:
    return BatchManifest.from_dict(
        {
            "game_key": "synthetic",
            "platform_key": "faceit",
            "batch_external_id": "batch-1",
            "metadata": {"tenant_id": "tenant-1"},
            "artifacts": [
                {
                    "artifact_external_id": "demo-1",
                    "artifact_type": "demo",
                    "sha256": VALID_SHA256,
                    "match_external_id": "match-1",
                    "participants": [{"external_user_id": "player-1"}],
                }
            ],
        }
    )


class WorkerPipelineTests(unittest.TestCase):
    def test_happy_path_materializes_vector_points_with_injected_adapter(self) -> None:
        adapter = SyntheticAdapter()
        service = BatchWorkflowService(adapter)

        result = service.run(
            synthetic_manifest(),
            {"demo-1": Path("synthetic-demo.dem")},
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.counts.artifacts, 1)
        self.assertEqual(result.counts.parsed_bundles, 1)
        self.assertEqual(result.counts.feature_sets, 1)
        self.assertEqual(result.counts.fingerprints, 1)
        self.assertEqual(result.counts.vector_points, 1)
        self.assertEqual(result.stage(WorkflowStage.PARSE).state, StageState.COMPLETED)
        self.assertEqual(adapter.parsed_paths, [Path("synthetic-demo.dem")])
        self.assertEqual(result.vector_points[0].vector, (1.0,))
        self.assertEqual(result.vector_points[0].payload["tenant_id"], "tenant-1")

    def test_validation_failure_skips_processing_stages(self) -> None:
        adapter = SyntheticAdapter(reject_manifest=True)
        service = BatchWorkflowService(adapter)

        result = service.run(
            synthetic_manifest(),
            {"demo-1": Path("synthetic-demo.dem")},
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.counts.errors, 1)
        self.assertEqual(result.counts.parsed_bundles, 0)
        self.assertEqual(result.stage(WorkflowStage.VALIDATE).state, StageState.FAILED)
        self.assertEqual(result.stage(WorkflowStage.PARSE).state, StageState.SKIPPED)
        self.assertEqual(adapter.parsed_paths, [])
        self.assertEqual(result.vector_points, ())

    def test_missing_artifact_path_is_validation_error(self) -> None:
        adapter = SyntheticAdapter()
        service = BatchWorkflowService(adapter)

        result = service.run(synthetic_manifest(), {})

        self.assertFalse(result.ok)
        self.assertEqual(result.stage(WorkflowStage.VALIDATE).state, StageState.FAILED)
        self.assertEqual(result.errors[0].path, "artifact_paths.demo-1")
        self.assertEqual(adapter.parsed_paths, [])


if __name__ == "__main__":
    unittest.main()
