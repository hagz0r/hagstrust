"""Endpoints for analyze jobs: upload demos, poll status, list players."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from hagstrust.api.dependencies import (
    get_runner,
    get_session,
    get_upload_dir,
)
from hagstrust.api.schemas import (
    AnalyzeJobCreatedResponse,
    JobPlayersResponse,
    JobStatusResponse,
    MatchItem,
    PlayerItem,
)
from hagstrust.api.state import spawn_background_task
from hagstrust.jobs import AnalyzeJobRunner
from hagstrust.storage.db.models import Account, Match, MatchParticipant, ProcessingJob
from hagstrust.storage.db.repositories import JobRepo, get_tenant_id_by_slug

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])

CHUNK_SIZE = 1024 * 1024


@router.post("/analyze", response_model=AnalyzeJobCreatedResponse)
async def create_analyze_job(
    request: Request,
    files: list[UploadFile] = File(...),
    session: AsyncSession = Depends(get_session),
    runner: AnalyzeJobRunner = Depends(get_runner),
    upload_dir: Path = Depends(get_upload_dir),
) -> AnalyzeJobCreatedResponse:
    if not files:
        raise HTTPException(status_code=400, detail="at least one .dem file is required")
    for upload in files:
        if not upload.filename or not upload.filename.lower().endswith(".dem"):
            raise HTTPException(
                status_code=400,
                detail=f"unsupported file: {upload.filename!r} (only .dem accepted)",
            )

    tenant_id = await get_tenant_id_by_slug(session, runner.tenant_slug)
    job_id = await JobRepo(session).create(
        tenant_id=tenant_id,
        job_type="analyze_demos",
        input_payload={
            "filenames": [upload.filename for upload in files],
            "tenant_slug": runner.tenant_slug,
            "platform_key": runner.platform_key,
        },
    )
    await session.commit()

    job_dir = upload_dir / str(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[Path] = []
    for upload in files:
        target = job_dir / Path(upload.filename).name
        with target.open("wb") as fp:
            while True:
                chunk = await upload.read(CHUNK_SIZE)
                if not chunk:
                    break
                fp.write(chunk)
        saved_paths.append(target)

    spawn_background_task(request.app, runner.run(job_id, saved_paths))

    return AnalyzeJobCreatedResponse(
        job_id=job_id,
        status="pending",
        demos_uploaded=len(saved_paths),
    )


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_job_status(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> JobStatusResponse:
    job = await JobRepo(session).get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    md = job.metadata_ or {}
    return JobStatusResponse(
        job_id=job.id,
        status=job.status,
        current_stage=md.get("current_stage"),
        total_demos=md.get("total_demos"),
        parsed_demos=md.get("parsed_demos"),
        feature_sets=md.get("feature_sets"),
        fingerprints=md.get("fingerprints"),
        error=job.error,
        started_at=job.started_at,
        finished_at=job.finished_at,
        metadata=md,
    )


@router.get("/{job_id}/players", response_model=JobPlayersResponse)
async def get_job_players(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> JobPlayersResponse:
    job = await JobRepo(session).get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    if job.status != "done":
        raise HTTPException(
            status_code=409,
            detail=f"job is in status '{job.status}', players are available only when done",
        )
    match_id_strs: list[str] = list(job.metadata_.get("match_ids", []))
    if not match_id_strs:
        return JobPlayersResponse(job_id=job.id, players=[])
    match_ids = [uuid.UUID(s) for s in match_id_strs]

    matches_rows = (
        await session.execute(select(Match).where(Match.id.in_(match_ids)))
    ).scalars().all()
    match_by_id = {row.id: row for row in matches_rows}

    participants_rows = (
        await session.execute(
            select(MatchParticipant).where(MatchParticipant.match_id.in_(match_ids))
        )
    ).scalars().all()

    account_ids = {p.account_id for p in participants_rows}
    accounts_rows = (
        await session.execute(select(Account).where(Account.id.in_(account_ids)))
    ).scalars().all()
    account_by_id = {row.id: row for row in accounts_rows}

    grouped: dict[uuid.UUID, list[MatchParticipant]] = {}
    for participant in participants_rows:
        grouped.setdefault(participant.account_id, []).append(participant)

    players: list[PlayerItem] = []
    for account_id, participants in grouped.items():
        account = account_by_id.get(account_id)
        if account is None:
            continue
        match_items: list[MatchItem] = []
        for participant in participants:
            match_row = match_by_id.get(participant.match_id)
            if match_row is None:
                continue
            match_items.append(
                MatchItem(
                    match_id=match_row.id,
                    external_match_id=match_row.external_match_id,
                    map_name=match_row.map_name,
                    started_at=match_row.started_at,
                    team_name=participant.team_name,
                )
            )
        players.append(
            PlayerItem(
                account_id=account.id,
                external_user_id=account.external_user_id,
                canonical_name=account.canonical_name,
                matches=sorted(match_items, key=lambda m: m.external_match_id),
            )
        )

    players.sort(key=lambda p: (p.canonical_name or p.external_user_id))
    return JobPlayersResponse(job_id=job.id, players=players)
