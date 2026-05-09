from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from hagstrust.sdk import PartnerBatchBuilder
from hagstrust.sdk.batch import sha256_file


class PartnerBatchBuilderTests(unittest.TestCase):
    def test_builder_creates_valid_manifest_from_reference(self) -> None:
        builder = PartnerBatchBuilder(
            game_key="cs2",
            platform_key="faceit",
            batch_external_id="week-1",
        )
        builder.add_artifact_reference(
            artifact_external_id="demo-1",
            artifact_type="demo",
            sha256="d" * 64,
            match_external_id="match-1",
            participants=[
                {
                    "external_user_id": "player1",
                    "display_name": "player1",
                    "rank": {"system": "faceit", "value": "10"},
                }
            ],
        )

        manifest = builder.to_manifest()

        self.assertTrue(builder.validate().ok)
        self.assertEqual(manifest.artifacts[0].participants[0].rank.value, "10")

    def test_upload_session_request_uses_local_file_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.dem"
            path.write_bytes(b"demo-content")
            builder = PartnerBatchBuilder(
                game_key="cs2",
                platform_key="faceit",
                batch_external_id="week-1",
            )
            builder.add_local_artifact(
                path=path,
                artifact_external_id="demo-1",
                artifact_type="demo",
                match_external_id="match-1",
                participants=[{"external_user_id": "player1"}],
            )

            request = builder.upload_session_request()

            self.assertEqual(request.artifacts[0].filename, "demo.dem")
            self.assertEqual(request.artifacts[0].size_bytes, len(b"demo-content"))
            self.assertEqual(request.artifacts[0].sha256, sha256_file(path))


if __name__ == "__main__":
    unittest.main()
