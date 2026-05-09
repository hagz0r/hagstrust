from __future__ import annotations

from collections.abc import Mapping
from importlib import import_module
from typing import Any

from hagstrust.vector.index import VectorPoint, VectorSearchResult


class QdrantDependencyError(RuntimeError):
    """Raised when the optional qdrant-client package is not available."""


class QdrantVectorIndex:
    """Qdrant-backed VectorIndex adapter with lazy optional dependency loading."""

    def __init__(
        self,
        client: Any | None = None,
        *,
        wait: bool = True,
        **client_kwargs: Any,
    ) -> None:
        self._client = client
        self._client_kwargs = client_kwargs
        self._models: Any | None = None
        self._wait = wait

    def ensure_collection(self, collection_name: str, vector_size: int) -> None:
        _validate_vector_size(vector_size)

        client = self._get_client()
        models = self._get_models()
        if client.collection_exists(collection_name):
            self._validate_existing_collection_size(collection_name, vector_size)
            return

        client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=vector_size,
                distance=models.Distance.COSINE,
            ),
        )

    def upsert(self, collection_name: str, points: list[VectorPoint]) -> None:
        if not points:
            return

        models = self._get_models()
        self._get_client().upsert(
            collection_name=collection_name,
            wait=self._wait,
            points=[
                models.PointStruct(
                    id=point.id,
                    vector=list(point.vector),
                    payload=dict(point.payload),
                )
                for point in points
            ],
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

        client = self._get_client()
        query_filter = self._qdrant_filter(filters)
        if hasattr(client, "query_points"):
            response = client.query_points(
                collection_name=collection_name,
                query=list(query_vector),
                query_filter=query_filter,
                limit=limit,
                with_payload=True,
            )
            hits = getattr(response, "points", response)
        else:
            hits = client.search(
                collection_name=collection_name,
                query_vector=list(query_vector),
                query_filter=query_filter,
                limit=limit,
                with_payload=True,
            )

        return [
            VectorSearchResult(
                point_id=str(hit.id),
                score=float(hit.score),
                payload=dict(hit.payload or {}),
            )
            for hit in hits
        ]

    def _get_client(self) -> Any:
        if self._client is None:
            qdrant_client = _import_qdrant_module("qdrant_client")
            self._client = qdrant_client.QdrantClient(**self._client_kwargs)
        return self._client

    def _get_models(self) -> Any:
        if self._models is None:
            self._models = _import_qdrant_module("qdrant_client.models")
        return self._models

    def _qdrant_filter(self, filters: dict[str, Any] | None) -> Any | None:
        if not filters:
            return None
        return _to_qdrant_filter(filters, self._get_models())

    def _validate_existing_collection_size(
        self,
        collection_name: str,
        vector_size: int,
    ) -> None:
        collection_info = self._get_client().get_collection(collection_name)
        existing_size = _extract_vector_size(collection_info)
        if existing_size is not None and existing_size != vector_size:
            raise ValueError(
                f"collection '{collection_name}' has vector size "
                f"{existing_size}, got {vector_size}"
            )


def _import_qdrant_module(module_name: str) -> Any:
    try:
        return import_module(module_name)
    except ImportError as exc:
        raise QdrantDependencyError(
            "QdrantVectorIndex requires the optional `qdrant-client` package. "
            "Install it with `uv add qdrant-client` or `pip install qdrant-client`."
        ) from exc


def _validate_vector_size(vector_size: int) -> None:
    if vector_size <= 0:
        raise ValueError("vector size must be greater than zero")


def _extract_vector_size(collection_info: Any) -> int | None:
    config = _read_attr(collection_info, "config")
    params = _read_attr(config, "params")
    vectors = _read_attr(params, "vectors")

    if isinstance(vectors, Mapping):
        if not vectors:
            return None
        vectors = next(iter(vectors.values()))

    size = _read_attr(vectors, "size")
    if size is None:
        return None
    return int(size)


def _read_attr(value: Any, key: str) -> Any:
    if value is None:
        return None
    if isinstance(value, Mapping):
        return value.get(key)
    return getattr(value, key, None)


def _to_qdrant_filter(filters: dict[str, Any], models: Any) -> Any:
    kwargs: dict[str, list[Any]] = {}
    for key in ("must", "should", "must_not"):
        conditions = filters.get(key)
        if conditions:
            kwargs[key] = [
                _to_qdrant_condition(condition, models)
                for condition in conditions
            ]
    return models.Filter(**kwargs)


def _to_qdrant_condition(condition: dict[str, Any], models: Any) -> Any:
    if "key" in condition and "match" in condition:
        return models.FieldCondition(
            key=condition["key"],
            match=_to_qdrant_match(condition["match"], models),
        )
    if any(key in condition for key in ("must", "should", "must_not")):
        return _to_qdrant_filter(condition, models)
    raise ValueError(f"unsupported vector filter condition: {condition}")


def _to_qdrant_match(match: dict[str, Any], models: Any) -> Any:
    if "value" in match:
        return models.MatchValue(value=match["value"])
    if "any" in match:
        return models.MatchAny(any=list(match["any"]))
    raise ValueError(f"unsupported vector match condition: {match}")
