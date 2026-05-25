"""Endpoints for analyze jobs: upload demos, poll status, list players."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hagstrust.api.dependencies import (
    get_runner,
    get_session,
    get_upload_dir,
)
from hagstrust.api.schemas import (
    AnalyzeFromUrlsRequest,
    AnalyzeJobCreatedResponse,
    JobPlayersResponse,
    JobStatusResponse,
    MatchItem,
    PlayerItem,
)
from hagstrust.api.state import spawn_background_task
from hagstrust.api.url_download import (
    DownloadedDemo,
    UrlDownloadError,
    download_and_extract,
)
from hagstrust.jobs import AnalyzeJobRunner, JobEvent
from hagstrust.storage.db.models import Account, Match, MatchParticipant
from hagstrust.storage.db.repositories import JobRepo, get_tenant_id_by_slug

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])

CHUNK_SIZE = 1024 * 1024
WS_HEARTBEAT_SECONDS = 25.0


def _isoformat_or_none(value: object) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()  # type: ignore[no-any-return]
    return str(value)


@router.post("/analyze", response_model=AnalyzeJobCreatedResponse)
async def create_analyze_job(
    request: Request,
    files: list[UploadFile] = File(...),
    game_key: str = Form("cs2"),
    session: AsyncSession = Depends(get_session),
    runner: AnalyzeJobRunner = Depends(get_runner),
    upload_dir: Path = Depends(get_upload_dir),
) -> AnalyzeJobCreatedResponse:
    if not files:
        raise HTTPException(status_code=400, detail="at least one artifact file is required")

    adapter = runner.registry.try_get(game_key)
    if adapter is None:
        registered = ", ".join(runner.registry.list_game_keys()) or "(none)"
        raise HTTPException(
            status_code=400,
            detail=f"unknown game_key={game_key!r}; registered: {registered}",
        )

    accepted = tuple(ext.lower() for ext in adapter.capabilities.accepted_extensions)
    if accepted:
        for upload in files:
            name = (upload.filename or "").lower()
            if not any(name.endswith(ext) for ext in accepted):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"unsupported file for game_key={game_key!r}: {upload.filename!r}; "
                        f"accepted extensions: {', '.join(accepted)}"
                    ),
                )

    tenant_id = await get_tenant_id_by_slug(session, runner.tenant_slug)
    job_id = await JobRepo(session).create(
        tenant_id=tenant_id,
        job_type="analyze_demos",
        input_payload={
            "filenames": [upload.filename for upload in files],
            "tenant_slug": runner.tenant_slug,
            "platform_key": runner.platform_key,
            "game_key": game_key,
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

    spawn_background_task(
        request.app, runner.run(job_id, saved_paths, game_key=game_key)
    )

    return AnalyzeJobCreatedResponse(
        job_id=job_id,
        status="pending",
        demos_uploaded=len(saved_paths),
    )


@router.post("/analyze-from-urls", response_model=AnalyzeJobCreatedResponse)
async def create_analyze_job_from_urls(
    request: Request,
    payload: AnalyzeFromUrlsRequest,
    session: AsyncSession = Depends(get_session),
    runner: AnalyzeJobRunner = Depends(get_runner),
    upload_dir: Path = Depends(get_upload_dir),
) -> AnalyzeJobCreatedResponse:
    if not payload.urls:
        raise HTTPException(status_code=400, detail="at least one url is required")

    adapter = runner.registry.try_get(payload.game_key)
    if adapter is None:
        registered = ", ".join(runner.registry.list_game_keys()) or "(none)"
        raise HTTPException(
            status_code=400,
            detail=f"unknown game_key={payload.game_key!r}; registered: {registered}",
        )

    tenant_id = await get_tenant_id_by_slug(session, runner.tenant_slug)
    job_id = await JobRepo(session).create(
        tenant_id=tenant_id,
        job_type="analyze_demos",
        input_payload={
            "urls": list(payload.urls),
            "tenant_slug": runner.tenant_slug,
            "platform_key": runner.platform_key,
            "game_key": payload.game_key,
        },
    )
    await session.commit()

    spawn_background_task(
        request.app,
        _download_and_analyze(
            runner=runner,
            job_id=job_id,
            urls=list(payload.urls),
            game_key=payload.game_key,
            upload_dir=upload_dir,
        ),
    )

    return AnalyzeJobCreatedResponse(
        job_id=job_id,
        status="pending",
        demos_uploaded=0,
    )


async def _download_and_analyze(
    *,
    runner: AnalyzeJobRunner,
    job_id: uuid.UUID,
    urls: list[str],
    game_key: str,
    upload_dir: Path,
) -> None:
    """Background coroutine: download every URL, then hand off to runner.run.

    Job metadata is updated before, during, and after the download stage so
    WebSocket subscribers see live progress. On any download failure the job
    is marked failed and the analyze pipeline is skipped.
    """
    job_dir = upload_dir / str(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    await runner._emit(  # noqa: SLF001 — runner exposes _emit for staged updates
        job_id,
        status="downloading",
        metadata={
            "current_stage": "downloading",
            "total_urls": len(urls),
            "downloaded_urls": 0,
        },
    )

    demo_paths: list[Path] = []
    try:
        for index, url in enumerate(urls):
            downloads = await download_and_extract(url, job_dir)
            demo_paths.extend(d.demo_path for d in downloads)
            await runner._emit(  # noqa: SLF001
                job_id,
                metadata={
                    "downloaded_urls": index + 1,
                    "total_demos": len(demo_paths),
                },
            )
    except UrlDownloadError as err:
        await runner._emit(  # noqa: SLF001
            job_id,
            status="failed",
            error=str(err),
            metadata={"current_stage": "downloading"},
        )
        return
    except Exception as err:
        await runner._emit(  # noqa: SLF001
            job_id,
            status="failed",
            error=f"download error: {err}",
            metadata={"current_stage": "downloading"},
        )
        return

    if not demo_paths:
        await runner._emit(  # noqa: SLF001
            job_id,
            status="failed",
            error="no .dem files extracted from supplied URLs",
            metadata={"current_stage": "downloading"},
        )
        return

    await runner.run(job_id, demo_paths, game_key=game_key)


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
        total_urls=md.get("total_urls"),
        downloaded_urls=md.get("downloaded_urls"),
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


@router.websocket("/{job_id}/events")
async def stream_job_events(websocket: WebSocket, job_id: uuid.UUID) -> None:
    """Push job status + metadata updates to a single subscriber as they happen.

    Sends a snapshot frame on connect, then every event the runner publishes
    via the in-process JobEventBus. Closes after a terminal event (done/failed)
    or on client disconnect. Heartbeat frames keep the socket alive when the
    runner is between updates.
    """
    bus = websocket.app.state.event_bus
    factory = websocket.app.state.session_factory
    await websocket.accept()

    async with factory() as session:
        job = await JobRepo(session).get(job_id)
        if job is None:
            await websocket.send_json(
                {"type": "error", "message": f"job {job_id} not found"}
            )
            await websocket.close(code=4404)
            return
        snapshot = JobEvent(
            job_id=job_id,
            status=job.status,
            metadata=dict(job.metadata_ or {}),
            error=job.error,
            started_at=_isoformat_or_none(job.started_at),
            finished_at=_isoformat_or_none(job.finished_at),
        )
    await websocket.send_json({**snapshot.to_dict(), "type": "job.snapshot"})
    is_terminal = snapshot.status in {"done", "failed"}

    queue = await bus.subscribe(job_id)
    try:
        if is_terminal:
            await websocket.close(code=1000)
            return
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=WS_HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat"})
                continue
            await websocket.send_json(event.to_dict())
            if event.status in {"done", "failed"}:
                break
    except WebSocketDisconnect:
        pass
    finally:
        await bus.unsubscribe(job_id, queue)
        try:
            await websocket.close()
        except RuntimeError:
            pass
