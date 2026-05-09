from __future__ import annotations

from dataclasses import dataclass, field
from math import sqrt
from threading import RLock
from typing import Any

from hagstrust.vector.index import VectorPoint, VectorSearchResult


@dataclass(slots=True)
class _MemoryCollection:
    vector_size: int
    points: dict[str, VectorPoint] = field(default_factory=dict)


class InMemoryVectorIndex:
    """Small deterministic VectorIndex implementation for tests and local runs."""

    def __init__(self) -> None:
        self._collections: dict[str, _MemoryCollection] = {}
        self._lock = RLock()

    def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        _validate_collection_name(collection_name)
        _validate_vector_size(vector_size)

        with self._lock:
            collection = self._collections.get(collection_name)
            if collection is None:
                self._collections[collection_name] = _MemoryCollection(vector_size)
                return
            if collection.vector_size != vector_size:
                raise ValueError(
                    f"collection '{collection_name}' has vector size "
                    f"{collection.vector_size}, got {vector_size}"
                )

    def upsert(self, collection_name: str, points: list[VectorPoint]) -> None:
        with self._lock:
            collection = self._get_collection(collection_name)
            for point in points:
                _validate_point_vector_size(collection_name, point, collection.vector_size)

            for point in points:
                collection.points[point.id] = VectorPoint(
                    id=point.id,
                    vector=tuple(float(value) for value in point.vector),
                    payload=dict(point.payload),
                )

    def search(
        self,
        collection_name: str,
        query_vector: tuple[float, ...],
        limit: int,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorSearchResult]:
        if limit <= 0:
            return []

        with self._lock:
            collection = self._get_collection(collection_name)
            if len(query_vector) != collection.vector_size:
                raise ValueError(
                    f"query vector for collection '{collection_name}' has size "
                    f"{len(query_vector)}, expected {collection.vector_size}"
                )

            query = tuple(float(value) for value in query_vector)
            results = [
                VectorSearchResult(
                    point_id=point.id,
                    score=_cosine_similarity(query, point.vector),
                    payload=dict(point.payload),
                )
                for point in collection.points.values()
                if _matches_filter(point.payload, filters)
            ]

        results.sort(key=lambda result: (-result.score, result.point_id))
        return results[:limit]

    def _get_collection(self, collection_name: str) -> _MemoryCollection:
        try:
            return self._collections[collection_name]
        except KeyError as exc:
            raise ValueError(f"collection '{collection_name}' does not exist") from exc


def _validate_collection_name(collection_name: str) -> None:
    if not collection_name:
        raise ValueError("collection name is required")


def _validate_vector_size(vector_size: int) -> None:
    if vector_size <= 0:
        raise ValueError("vector size must be greater than zero")


def _validate_point_vector_size(
    collection_name: str,
    point: VectorPoint,
    expected_size: int,
) -> None:
    if len(point.vector) != expected_size:
        raise ValueError(
            f"point '{point.id}' for collection '{collection_name}' has vector size "
            f"{len(point.vector)}, expected {expected_size}"
        )


def _cosine_similarity(
    left: tuple[float, ...],
    right: tuple[float, ...],
) -> float:
    left_norm = sqrt(sum(value * value for value in left))
    right_norm = sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return sum(left_value * right_value for left_value, right_value in zip(left, right)) / (
        left_norm * right_norm
    )


def _matches_filter(
    payload: dict[str, Any],
    filters: dict[str, Any] | None,
) -> bool:
    if not filters:
        return True

    must = filters.get("must", ())
    if any(not _matches_condition(payload, condition) for condition in must):
        return False

    should = filters.get("should", ())
    if should and not any(_matches_condition(payload, condition) for condition in should):
        return False

    must_not = filters.get("must_not", ())
    if any(_matches_condition(payload, condition) for condition in must_not):
        return False

    return True


def _matches_condition(payload: dict[str, Any], condition: dict[str, Any]) -> bool:
    if "key" in condition and "match" in condition:
        return _matches_field_condition(payload, condition)
    if any(key in condition for key in ("must", "should", "must_not")):
        return _matches_filter(payload, condition)
    raise ValueError(f"unsupported vector filter condition: {condition}")


def _matches_field_condition(
    payload: dict[str, Any],
    condition: dict[str, Any],
) -> bool:
    match = condition["match"]
    actual = payload.get(condition["key"])

    if "value" in match:
        return actual == match["value"]
    if "any" in match:
        return actual in set(match["any"])
    raise ValueError(f"unsupported vector match condition: {condition}")
