"""Vector index contracts for fingerprint search."""

from hagstrust.vector.index import (
    VectorIndex,
    VectorPoint,
    VectorSearchResult,
    collection_name_for_fingerprint,
    ensure_fingerprint_collection,
    point_id_for_fingerprint,
    search_similar_fingerprints,
    upsert_fingerprints,
    vector_point_from_fingerprint,
)
from hagstrust.vector.filters import global_network_filter, same_game_filter
from hagstrust.vector.memory import InMemoryVectorIndex
from hagstrust.vector.qdrant import QdrantDependencyError, QdrantVectorIndex

__all__ = [
    "InMemoryVectorIndex",
    "QdrantDependencyError",
    "QdrantVectorIndex",
    "VectorIndex",
    "VectorPoint",
    "VectorSearchResult",
    "collection_name_for_fingerprint",
    "ensure_fingerprint_collection",
    "global_network_filter",
    "point_id_for_fingerprint",
    "search_similar_fingerprints",
    "same_game_filter",
    "upsert_fingerprints",
    "vector_point_from_fingerprint",
]
