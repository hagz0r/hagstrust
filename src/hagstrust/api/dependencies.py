"""FastAPI dependencies: session, runner, qdrant, upload dir."""

from __future__ import annotations

from pathlib import Path
from typing import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from hagstrust.jobs import AnalyzeJobRunner, JobEventBus
from hagstrust.vector.qdrant import QdrantVectorIndex


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as session:
        yield session


def get_runner(request: Request) -> AnalyzeJobRunner:
    return request.app.state.runner


def get_qdrant(request: Request) -> QdrantVectorIndex:
    return request.app.state.qdrant


def get_event_bus(request: Request) -> JobEventBus:
    return request.app.state.event_bus


def get_upload_dir(request: Request) -> Path:
    return request.app.state.upload_dir
