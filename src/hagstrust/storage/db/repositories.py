"""Async repositories for hagstrust enterprise schema.

These repositories accept an `AsyncSession` and perform idempotent upserts so
that re-running the analyze pipeline on the same demo doesn't create duplicates.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from hagstrust.storage.db.models import (
    Account,
    Batch,
    FeatureSetRow,
    Fingerprint,
    Match,
    MatchParticipant,
    ProcessingJob,
    Tenant,
)


async def get_tenant_id_by_slug(session: AsyncSession, slug: str) -> uuid.UUID:
    result = await session.execute(select(Tenant.id).where(Tenant.slug == slug))
    tenant_id = result.scalar_one_or_none()
    if tenant_id is None:
        raise ValueError(f"tenant '{slug}' not found — seed it first")
    return tenant_id


class AccountRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        *,
        tenant_id: uuid.UUID,
        game_key: str,
        platform_key: str,
        external_user_id: str,
        canonical_name: str | None = None,
    ) -> uuid.UUID:
        stmt = (
            pg_insert(Account)
            .values(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=platform_key,
                external_user_id=external_user_id,
                canonical_name=canonical_name,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "game_key", "platform_key", "external_user_id"],
                set_={
                    "canonical_name": canonical_name,
                    "updated_at": datetime.utcnow(),
                },
            )
            .returning(Account.id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()


class MatchRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        *,
        tenant_id: uuid.UUID,
        game_key: str,
        platform_key: str,
        external_match_id: str,
        map_name: str | None = None,
        started_at: datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> uuid.UUID:
        stmt = (
            pg_insert(Match)
            .values(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=platform_key,
                external_match_id=external_match_id,
                map_name=map_name,
                started_at=started_at,
                metadata_=metadata or {},
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "game_key", "platform_key", "external_match_id"],
                set_={
                    "map_name": map_name,
                    "started_at": started_at,
                    "metadata": metadata or {},
                    "updated_at": datetime.utcnow(),
                },
            )
            .returning(Match.id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()


class MatchParticipantRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        *,
        match_id: uuid.UUID,
        account_id: uuid.UUID,
        team_name: str | None = None,
    ) -> None:
        stmt = (
            pg_insert(MatchParticipant)
            .values(
                match_id=match_id,
                account_id=account_id,
                team_name=team_name,
            )
            .on_conflict_do_update(
                index_elements=["match_id", "account_id"],
                set_={"team_name": team_name},
            )
        )
        await self.session.execute(stmt)


class FeatureSetRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        *,
        tenant_id: uuid.UUID,
        game_key: str,
        platform_key: str,
        account_id: uuid.UUID,
        match_id: uuid.UUID | None,
        feature_version: str,
        scope: str,
        values: dict[str, Any],
        completeness_score: float,
        sample_count: int,
        metadata: dict[str, Any] | None = None,
    ) -> uuid.UUID:
        stmt = (
            pg_insert(FeatureSetRow)
            .values(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=platform_key,
                account_id=account_id,
                match_id=match_id,
                feature_version=feature_version,
                scope=scope,
                values=values,
                completeness_score=completeness_score,
                sample_count=sample_count,
                metadata_=metadata or {},
            )
            .on_conflict_do_update(
                index_elements=["account_id", "match_id", "feature_version", "scope"],
                set_={
                    "values": values,
                    "completeness_score": completeness_score,
                    "sample_count": sample_count,
                    "metadata": metadata or {},
                },
            )
            .returning(FeatureSetRow.id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()

    async def list_by_account_and_version(
        self,
        account_id: uuid.UUID,
        feature_version: str,
    ) -> Sequence[FeatureSetRow]:
        stmt = (
            select(FeatureSetRow)
            .where(FeatureSetRow.account_id == account_id)
            .where(FeatureSetRow.feature_version == feature_version)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()


class FingerprintRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        *,
        tenant_id: uuid.UUID,
        game_key: str,
        platform_key: str,
        account_id: uuid.UUID,
        feature_version: str,
        qdrant_collection: str,
        qdrant_point_id: str,
        vector_checksum: str,
        sample_count: int,
        completeness_score: float,
        metadata: dict[str, Any] | None = None,
    ) -> uuid.UUID:
        stmt = (
            pg_insert(Fingerprint)
            .values(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=platform_key,
                account_id=account_id,
                feature_version=feature_version,
                qdrant_collection=qdrant_collection,
                qdrant_point_id=qdrant_point_id,
                vector_checksum=vector_checksum,
                sample_count=sample_count,
                completeness_score=completeness_score,
                metadata_=metadata or {},
            )
            .on_conflict_do_update(
                index_elements=["account_id", "feature_version", "game_key"],
                set_={
                    "qdrant_collection": qdrant_collection,
                    "qdrant_point_id": qdrant_point_id,
                    "vector_checksum": vector_checksum,
                    "sample_count": sample_count,
                    "completeness_score": completeness_score,
                    "metadata": metadata or {},
                    "updated_at": datetime.utcnow(),
                },
            )
            .returning(Fingerprint.id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()


class BatchRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        *,
        tenant_id: uuid.UUID,
        game_key: str,
        platform_key: str,
        batch_external_id: str,
        status: str,
        artifact_count: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> uuid.UUID:
        stmt = (
            pg_insert(Batch)
            .values(
                tenant_id=tenant_id,
                game_key=game_key,
                platform_key=platform_key,
                batch_external_id=batch_external_id,
                status=status,
                artifact_count=artifact_count,
                metadata_=metadata or {},
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "batch_external_id"],
                set_={
                    "status": status,
                    "artifact_count": artifact_count,
                    "metadata": metadata or {},
                    "updated_at": datetime.utcnow(),
                },
            )
            .returning(Batch.id)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()


class JobRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        tenant_id: uuid.UUID,
        job_type: str,
        input_payload: dict[str, Any],
        batch_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        job = ProcessingJob(
            tenant_id=tenant_id,
            batch_id=batch_id,
            job_type=job_type,
            status="pending",
            input_payload=input_payload,
            metadata_={},
        )
        self.session.add(job)
        await self.session.flush()
        return job.id

    async def get(self, job_id: uuid.UUID) -> ProcessingJob | None:
        result = await self.session.execute(
            select(ProcessingJob).where(ProcessingJob.id == job_id)
        )
        return result.scalar_one_or_none()

    async def update_status(
        self,
        job_id: uuid.UUID,
        *,
        status: str | None = None,
        error: str | None = None,
        metadata: dict[str, Any] | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
        batch_id: uuid.UUID | None = None,
    ) -> None:
        """Update fields that are non-None. Metadata is merged into the existing
        JSONB blob, not replaced — partial updates from progress callbacks
        preserve fields written by earlier stages.
        """
        job = await self.get(job_id)
        if job is None:
            raise ValueError(f"processing job {job_id} not found")
        if status is not None:
            job.status = status
        if error is not None:
            job.error = error
        if metadata is not None:
            merged = dict(job.metadata_ or {})
            merged.update(metadata)
            job.metadata_ = merged
        if started_at is not None:
            job.started_at = started_at
        if finished_at is not None:
            job.finished_at = finished_at
        if batch_id is not None:
            job.batch_id = batch_id
        await self.session.flush()
