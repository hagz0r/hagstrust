"""End-to-end analyze job: parse demos -> features -> fingerprints -> DB + Qdrant.

The runner is async-driven from FastAPI but the CPU-heavy parsing is dispatched
to a thread pool via `asyncio.to_thread` to avoid blocking the event loop.

Persistence is split into four phases tracked in `processing_jobs.metadata`:
  1. parsing      — awpy parses demos
  2. extracting   — features + fingerprints built in-memory
  3. persisting   — Postgres + Qdrant writes
  4. done | failed
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hagstrust.adapters.base import AdapterRegistry, GameAdapter
from hagstrust.core.canonical import CanonicalParticipant
from hagstrust.core.features import FeatureSet, FingerprintVector
from hagstrust.features import build_fingerprints
from hagstrust.jobs.events import JobEvent, JobEventBus
from hagstrust.jobs.keys import (
    aggregated_point_id,
    per_match_collection_name,
    per_match_point_id,
)
from hagstrust.sdk.batch import PartnerBatchBuilder
from hagstrust.storage.db.repositories import (
    AccountRepo,
    BatchRepo,
    FeatureSetRepo,
    FingerprintRepo,
    JobRepo,
    MatchParticipantRepo,
    MatchRepo,
    get_tenant_id_by_slug,
)
from hagstrust.vector import (
    VectorPoint,
    collection_name_for_fingerprint,
)
from hagstrust.vector.qdrant import QdrantVectorIndex
from hagstrust.worker.pipeline import (
    BatchWorkflowResult,
    DefaultRawArtifactFactory,
    WorkflowCounts,
)

LOGGER = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], None]


def _now_utc() -> datetime:
    return datetime.now(tz=timezone.utc)


def _isoformat_or_none(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class AnalyzeJobRunner:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        qdrant: QdrantVectorIndex,
        registry: AdapterRegistry,
        *,
        tenant_slug: str = "local",
        platform_key: str = "local",
        event_bus: JobEventBus | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.qdrant = qdrant
        self.registry = registry
        self.tenant_slug = tenant_slug
        self.platform_key = platform_key
        self.event_bus = event_bus

    async def run(
        self,
        job_id: uuid.UUID,
        demo_paths: list[Path],
        *,
        game_key: str,
    ) -> None:
        adapter = self.registry.try_get(game_key)
        if adapter is None:
            await self._emit(
                job_id,
                status="failed",
                finished_at=_now_utc(),
                error=f"no adapter registered for game_key={game_key!r}",
            )
            return

        loop = asyncio.get_running_loop()

        def progress_threadsafe(parsed: int, total: int) -> None:
            asyncio.run_coroutine_threadsafe(
                self._emit(
                    job_id,
                    metadata={
                        "current_stage": "parse",
                        "total_demos": total,
                        "parsed_demos": parsed,
                    },
                ),
                loop,
            )

        try:
            await self._emit(
                job_id,
                status="parsing",
                started_at=_now_utc(),
                metadata={
                    "current_stage": "parse",
                    "total_demos": len(demo_paths),
                    "parsed_demos": 0,
                },
            )

            result = await asyncio.to_thread(
                self._parse_with_progress_sync, demo_paths, progress_threadsafe, adapter, game_key
            )

            if not result.ok:
                error_msgs = [error.message for error in result.errors]
                await self._emit(
                    job_id,
                    status="failed",
                    finished_at=_now_utc(),
                    error="; ".join(error_msgs) or "pipeline reported errors",
                )
                return

            await self._emit(
                job_id,
                status="persisting",
                metadata={
                    "current_stage": "persist",
                    "feature_sets": result.counts.feature_sets,
                    "fingerprints": result.counts.fingerprints,
                },
            )

            persisted = await self._persist(job_id, result, adapter, game_key)

            await self._emit(
                job_id,
                status="done",
                finished_at=_now_utc(),
                metadata={
                    "current_stage": "done",
                    "batch_id": str(persisted["batch_id"]),
                    "match_ids": [str(mid) for mid in persisted["match_ids"].values()],
                    "account_count": len(persisted["account_ids"]),
                },
            )
        except Exception as err:
            LOGGER.exception("analyze job %s failed", job_id)
            await self._emit(
                job_id,
                status="failed",
                finished_at=_now_utc(),
                error=f"{type(err).__name__}: {err}",
            )

    def _parse_with_progress_sync(
        self,
        demo_paths: list[Path],
        on_demo_parsed: ProgressCallback,
        adapter: GameAdapter,
        game_key: str,
    ) -> BatchWorkflowResult:
        """Build manifest, parse demos one-at-a-time, build features and
        fingerprints. Calls ``on_demo_parsed(parsed, total)`` after every
        successful demo parse so the runner can stream progress updates.

        Returns a ``BatchWorkflowResult`` constructed manually so that the
        existing ``_persist`` consumer keeps working unchanged.
        """
        timestamp = _now_utc().strftime("%Y%m%dT%H%M%SZ")
        builder = PartnerBatchBuilder(
            game_key=game_key,
            platform_key=self.platform_key,
            batch_external_id=f"job-{timestamp}-{uuid.uuid4().hex[:8]}",
            metadata={"tenant_id": self.tenant_slug},
        )
        artifact_type = adapter.capabilities.supported_artifact_types[0] if adapter.capabilities.supported_artifact_types else "demo"
        artifact_paths: dict[str, Path] = {}
        for demo_path in demo_paths:
            resolved = demo_path.expanduser().resolve()
            if not resolved.is_file():
                raise FileNotFoundError(f"artifact file not found: {resolved}")
            artifact_external_id = resolved.name
            match_external_id = resolved.stem
            builder.add_local_artifact(
                path=resolved,
                artifact_external_id=artifact_external_id,
                artifact_type=artifact_type,
                match_external_id=match_external_id,
            )
            artifact_paths[artifact_external_id] = resolved
        manifest = builder.to_manifest()

        validation = manifest.validate()
        adapter_validation = adapter.validate_manifest(manifest)
        seen = {(issue.path, issue.message, issue.severity) for issue in validation.issues}
        for issue in adapter_validation.issues:
            key = (issue.path, issue.message, issue.severity)
            if key not in seen:
                validation.issues.append(issue)
                seen.add(key)

        if not validation.ok:
            from hagstrust.worker.pipeline import WorkflowError, WorkflowStage

            errors = tuple(
                WorkflowError(stage=WorkflowStage.VALIDATE, message=issue.message, path=issue.path)
                for issue in validation.errors
            )
            return BatchWorkflowResult(
                game_key=manifest.game_key,
                platform_key=manifest.platform_key,
                batch_external_id=manifest.batch_external_id,
                ok=False,
                validation=validation,
                counts=WorkflowCounts(artifacts=len(manifest.artifacts), errors=len(errors)),
                stages=(),
                errors=errors,
            )

        canonical_bundles = []
        factory = DefaultRawArtifactFactory(default_tenant_id=self.tenant_slug)
        total = len(manifest.artifacts)
        for index, artifact in enumerate(manifest.artifacts):
            local_path = Path(artifact_paths[artifact.artifact_external_id])
            raw_artifact = factory.build(manifest, artifact, local_path)
            bundle = adapter.parse_artifact(raw_artifact)
            canonical_bundles.append(bundle)
            try:
                on_demo_parsed(index + 1, total)
            except Exception:
                LOGGER.exception("progress callback failed for demo %s", artifact.artifact_external_id)

        feature_sets: list[FeatureSet] = []
        for bundle in canonical_bundles:
            feature_sets.extend(adapter.extract_features(bundle))

        fingerprints = build_fingerprints(adapter, feature_sets)

        counts = WorkflowCounts(
            artifacts=total,
            parsed_bundles=len(canonical_bundles),
            feature_sets=len(feature_sets),
            fingerprints=len(fingerprints),
            vector_points=len(fingerprints),
            errors=0,
        )
        return BatchWorkflowResult(
            game_key=manifest.game_key,
            platform_key=manifest.platform_key,
            batch_external_id=manifest.batch_external_id,
            ok=True,
            validation=validation,
            counts=counts,
            stages=(),
            errors=(),
            canonical_bundles=tuple(canonical_bundles),
            feature_sets=tuple(feature_sets),
            fingerprints=tuple(fingerprints),
            vector_points=(),
        )

    async def _persist(
        self,
        job_id: uuid.UUID,
        result: BatchWorkflowResult,
        adapter: GameAdapter,
        game_key: str,
    ) -> dict[str, Any]:
        async with self.session_factory() as session:
            tenant_id = await get_tenant_id_by_slug(session, self.tenant_slug)

            batch_id = await BatchRepo(session).upsert(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=self.platform_key,
                batch_external_id=result.batch_external_id,
                status="ok" if result.ok else "error",
                artifact_count=result.counts.artifacts,
            )
            await JobRepo(session).update_status(
                job_id, status="persisting", batch_id=batch_id
            )

            account_ids = await self._upsert_accounts(session, tenant_id, game_key, result)
            match_ids = await self._upsert_matches(session, tenant_id, game_key, result)
            await self._upsert_match_participants(session, account_ids, match_ids, result)
            await self._upsert_feature_sets(session, tenant_id, account_ids, match_ids, result)

            per_match_points, agg_points = self._build_vector_points(
                tenant_id, account_ids, match_ids, result, adapter
            )
            await self._upsert_aggregated_fingerprints(
                session, tenant_id, account_ids, agg_points
            )
            await session.commit()

        await asyncio.to_thread(self._upsert_qdrant, per_match_points, agg_points)

        return {
            "batch_id": batch_id,
            "account_ids": account_ids,
            "match_ids": match_ids,
        }

    async def _upsert_accounts(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        game_key: str,
        result: BatchWorkflowResult,
    ) -> dict[str, uuid.UUID]:
        account_ids: dict[str, uuid.UUID] = {}
        repo = AccountRepo(session)
        seen: dict[str, CanonicalParticipant] = {}
        for bundle in result.canonical_bundles:
            for participant in bundle.participants:
                seen.setdefault(participant.external_user_id, participant)
        for external_user_id, participant in seen.items():
            account_id = await repo.upsert(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=self.platform_key,
                external_user_id=external_user_id,
                canonical_name=participant.display_name,
            )
            account_ids[external_user_id] = account_id
        return account_ids

    async def _upsert_matches(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        game_key: str,
        result: BatchWorkflowResult,
    ) -> dict[str, uuid.UUID]:
        repo = MatchRepo(session)
        match_ids: dict[str, uuid.UUID] = {}
        for bundle in result.canonical_bundles:
            metadata = {k: v for k, v in bundle.metadata.items() if v is not None}
            match_id = await repo.upsert(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=self.platform_key,
                external_match_id=bundle.match_external_id,
                map_name=bundle.metadata.get("map_name"),
                metadata=metadata,
            )
            match_ids[bundle.match_external_id] = match_id
        return match_ids

    async def _upsert_match_participants(
        self,
        session: AsyncSession,
        account_ids: Mapping[str, uuid.UUID],
        match_ids: Mapping[str, uuid.UUID],
        result: BatchWorkflowResult,
    ) -> None:
        repo = MatchParticipantRepo(session)
        for bundle in result.canonical_bundles:
            match_id = match_ids.get(bundle.match_external_id)
            if match_id is None:
                continue
            for participant in bundle.participants:
                account_id = account_ids.get(participant.external_user_id)
                if account_id is None:
                    continue
                await repo.upsert(
                    match_id=match_id,
                    account_id=account_id,
                    team_name=participant.team,
                )

    async def _upsert_feature_sets(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        account_ids: Mapping[str, uuid.UUID],
        match_ids: Mapping[str, uuid.UUID],
        result: BatchWorkflowResult,
    ) -> None:
        repo = FeatureSetRepo(session)
        for feature_set in result.feature_sets:
            account_id = account_ids.get(feature_set.external_user_id)
            if account_id is None:
                continue
            match_id = (
                match_ids.get(feature_set.match_external_id)
                if feature_set.match_external_id
                else None
            )
            await repo.upsert(
                tenant_id=tenant_id,
                game_key=feature_set.game_key,
                platform_key=feature_set.platform_key,
                account_id=account_id,
                match_id=match_id,
                feature_version=feature_set.feature_version,
                scope=str(feature_set.scope),
                values=feature_set.values,
                completeness_score=feature_set.completeness_score,
                sample_count=feature_set.sample_count,
            )

    def _build_vector_points(
        self,
        tenant_id: uuid.UUID,
        account_ids: Mapping[str, uuid.UUID],
        match_ids: Mapping[str, uuid.UUID],
        result: BatchWorkflowResult,
        adapter: GameAdapter,
    ) -> tuple[dict[str, list[VectorPoint]], dict[str, list[tuple[FingerprintVector, VectorPoint]]]]:
        per_match: dict[str, list[VectorPoint]] = {}
        for feature_set in result.feature_sets:
            account_id = account_ids.get(feature_set.external_user_id)
            match_external_id = feature_set.match_external_id
            match_id = match_ids.get(match_external_id) if match_external_id else None
            if account_id is None or match_id is None:
                continue
            game_fp = adapter.build_game_fingerprint([feature_set])
            universal_fp = adapter.map_to_universal_traits([feature_set])
            for fp in (game_fp, universal_fp):
                collection = per_match_collection_name(fp.game_key, fp.feature_version)
                point_id = per_match_point_id(
                    str(account_id), str(match_id), fp.feature_version
                )
                payload = {
                    "tenant_id": str(tenant_id),
                    "account_id": str(account_id),
                    "match_id": str(match_id),
                    "external_user_id": feature_set.external_user_id,
                    "external_match_id": match_external_id,
                    "game_key": fp.game_key,
                    "feature_version": fp.feature_version,
                    "sample_count": fp.sample_count,
                    "completeness_score": fp.completeness_score,
                    "canonical_name": feature_set.metadata.get("canonical_name"),
                }
                per_match.setdefault(collection, []).append(
                    VectorPoint(id=point_id, vector=fp.vector, payload=payload)
                )

        aggregated: dict[str, list[tuple[FingerprintVector, VectorPoint]]] = {}
        for fp in build_fingerprints(adapter, list(result.feature_sets)):
            account_id = account_ids.get(fp.external_user_id)
            if account_id is None:
                continue
            collection = collection_name_for_fingerprint(fp)
            point_id = aggregated_point_id(
                str(tenant_id),
                fp.game_key,
                fp.platform_key,
                fp.external_user_id,
                fp.feature_version,
            )
            payload = {
                "tenant_id": str(tenant_id),
                "account_id": str(account_id),
                "external_user_id": fp.external_user_id,
                "game_key": fp.game_key,
                "feature_version": fp.feature_version,
                "sample_count": fp.sample_count,
                "completeness_score": fp.completeness_score,
            }
            aggregated.setdefault(collection, []).append(
                (fp, VectorPoint(id=point_id, vector=fp.vector, payload=payload))
            )
        return per_match, aggregated

    async def _upsert_aggregated_fingerprints(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        account_ids: Mapping[str, uuid.UUID],
        aggregated: dict[str, list[tuple[FingerprintVector, VectorPoint]]],
    ) -> None:
        repo = FingerprintRepo(session)
        for collection, items in aggregated.items():
            for fp, point in items:
                account_id = account_ids.get(fp.external_user_id)
                if account_id is None:
                    continue
                await repo.upsert(
                    tenant_id=tenant_id,
                    game_key=fp.game_key,
                    platform_key=fp.platform_key,
                    account_id=account_id,
                    feature_version=fp.feature_version,
                    qdrant_collection=collection,
                    qdrant_point_id=point.id,
                    vector_checksum=fp.checksum_input(),
                    sample_count=fp.sample_count,
                    completeness_score=fp.completeness_score,
                )

    def _upsert_qdrant(
        self,
        per_match: dict[str, list[VectorPoint]],
        aggregated: dict[str, list[tuple[FingerprintVector, VectorPoint]]],
    ) -> None:
        for collection, points in per_match.items():
            if not points:
                continue
            self.qdrant.ensure_collection(collection, len(points[0].vector))
            self.qdrant.upsert(collection, points)
        for collection, items in aggregated.items():
            if not items:
                continue
            points = [point for _, point in items]
            self.qdrant.ensure_collection(collection, len(points[0].vector))
            self.qdrant.upsert(collection, points)

    async def _emit(
        self,
        job_id: uuid.UUID,
        *,
        status: str | None = None,
        error: str | None = None,
        metadata: dict[str, Any] | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
    ) -> None:
        """Persist the partial update, then publish a JobEvent reflecting the
        merged post-update job state so WS subscribers see exactly what the DB
        now holds."""
        async with self.session_factory() as session:
            repo = JobRepo(session)
            await repo.update_status(
                job_id,
                status=status,
                error=error,
                metadata=metadata,
                started_at=started_at,
                finished_at=finished_at,
            )
            await session.commit()

            if self.event_bus is not None:
                job = await repo.get(job_id)
                if job is not None:
                    event = JobEvent(
                        job_id=job_id,
                        status=job.status,
                        metadata=dict(job.metadata_ or {}),
                        error=job.error,
                        started_at=_isoformat_or_none(job.started_at),
                        finished_at=_isoformat_or_none(job.finished_at),
                    )
                    await self.event_bus.publish(event)
