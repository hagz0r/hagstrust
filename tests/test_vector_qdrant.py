from __future__ import annotations

import unittest
from unittest.mock import patch

from hagstrust.vector import QdrantDependencyError, QdrantVectorIndex


class QdrantVectorIndexTests(unittest.TestCase):
    def test_missing_optional_dependency_has_actionable_error(self) -> None:
        index = QdrantVectorIndex(url="http://localhost:6333")

        with patch(
            "hagstrust.vector.qdrant.import_module",
            side_effect=ImportError("no qdrant_client"),
        ):
            with self.assertRaisesRegex(QdrantDependencyError, "qdrant-client"):
                index.ensure_collection("players", 2)


if __name__ == "__main__":
    unittest.main()
