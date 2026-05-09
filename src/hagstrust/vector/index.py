from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

from hagstrust.core.features import FingerprintVector
from hagstrust.storage.object_keys import sanitize_key_part


def _collection_safe(value: str) -> str:
    return sanitize_key_part(value).replace(".", "_").replace(":", "_").lower()


def collection_name_for_fingerprint(fingerprint: FingerprintVector) -> str:
    feature_version = _collection_safe(fingerprint.feature_version)
    if fingerprint.game_key == "universal":
        return f"universal_traits__{feature_version}"
    return f"game_fingerprints__{_collection_safe(fingerprint.game_key)}__{feature_version}"


def point_id_for_fingerprint(fingerprint: FingerprintVector) -> str:
    raw = "|".join(
        [
            fingerprint.tenant_id,
            fingerprint.game_key,
            fingerprint.platform_key,
            fingerprint.external_user_id,
            fingerprint.feature_version,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class VectorPoint:
    id: str
    vector: tuple[float, ...]
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class VectorSearchResult:
    point_id: str
    score: float
    payload: dict[str, Any] = field(default_factory=dict)


class VectorIndex(Protocol):
    def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        ...

    def upsert(self, collection_name: str, points: list[VectorPoint]) -> None:
        ...

    def search(
        self,
        collection_name: str,
        query_vector: tuple[float, ...],
        limit: int,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorSearchResult]:
        ...


def vector_point_from_fingerprint(fingerprint: FingerprintVector) -> VectorPoint:
    return VectorPoint(
        id=point_id_for_fingerprint(fingerprint),
        vector=fingerprint.vector,
        payload={
            "tenant_id": fingerprint.tenant_id,
            "game_key": fingerprint.game_key,
            "platform_key": fingerprint.platform_key,
            "external_user_id": fingerprint.external_user_id,
            "feature_version": fingerprint.feature_version,
            "sample_count": fingerprint.sample_count,
            "completeness_score": fingerprint.completeness_score,
            **fingerprint.metadata,
        },
    )


def ensure_fingerprint_collection(
    index: VectorIndex,
    fingerprint: FingerprintVector,
) -> str:
    collection_name = collection_name_for_fingerprint(fingerprint)
    index.ensure_collection(collection_name, len(fingerprint.vector))
    return collection_name


def upsert_fingerprints(
    index: VectorIndex,
    fingerprints: Iterable[FingerprintVector],
) -> dict[str, int]:
    grouped_points: dict[str, list[VectorPoint]] = {}
    vector_sizes: dict[str, int] = {}

    for fingerprint in fingerprints:
        collection_name = collection_name_for_fingerprint(fingerprint)
        vector_size = len(fingerprint.vector)
        existing_size = vector_sizes.get(collection_name)
        if existing_size is not None and existing_size != vector_size:
            raise ValueError(
                f"collection '{collection_name}' has mixed vector sizes: "
                f"{existing_size} and {vector_size}"
            )
        vector_sizes[collection_name] = vector_size
        grouped_points.setdefault(collection_name, []).append(
            vector_point_from_fingerprint(fingerprint)
        )

    for collection_name, points in grouped_points.items():
        index.ensure_collection(collection_name, vector_sizes[collection_name])
        index.upsert(collection_name, points)

    return {
        collection_name: len(points)
        for collection_name, points in grouped_points.items()
    }


def search_similar_fingerprints(
    index: VectorIndex,
    fingerprint: FingerprintVector,
    limit: int,
    filters: dict[str, Any] | None = None,
) -> list[VectorSearchResult]:
    collection_name = ensure_fingerprint_collection(index, fingerprint)
    return index.search(collection_name, fingerprint.vector, limit, filters)
