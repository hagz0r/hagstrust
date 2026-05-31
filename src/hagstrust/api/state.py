"""FastAPI lifespan: build engine, session_factory, qdrant client, and runner."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, AsyncIterator

from hagstrust.adapters.base import AdapterRegistry
from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.jobs import AnalyzeJobRunner, JobEventBus
from hagstrust.observability import configure_logging, init_sentry
from hagstrust.storage.db import (
    create_async_engine_from_config,
    create_session_factory,
    default_db_config,
)
from hagstrust.vector.qdrant import QdrantVectorIndex

if TYPE_CHECKING:
    from fastapi import FastAPI


DEFAULT_UPLOAD_DIR = Path("data/uploads")


@asynccontextmanager
async def lifespan(app: "FastAPI") -> AsyncIterator[None]:
    configure_logging()
    init_sentry()
    config = default_db_config()
    engine = create_async_engine_from_config(config)
    session_factory = create_session_factory(engine)
    qdrant = QdrantVectorIndex(url=config.qdrant_url, api_key=config.qdrant_api_key)
    event_bus = JobEventBus()

    registry = AdapterRegistry()
    registry.register(CS2Adapter())
    # Future: registry.register(ValorantAdapter()) etc.

    runner = AnalyzeJobRunner(
        session_factory=session_factory,
        qdrant=qdrant,
        registry=registry,
        event_bus=event_bus,
    )

    upload_dir = DEFAULT_UPLOAD_DIR
    upload_dir.mkdir(parents=True, exist_ok=True)

    app.state.config = config
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.qdrant = qdrant
    app.state.event_bus = event_bus
    app.state.registry = registry
    app.state.runner = runner
    app.state.upload_dir = upload_dir
    app.state.background_tasks = set()

    try:
        yield
    finally:
        for task in list(app.state.background_tasks):
            task.cancel()
        if app.state.background_tasks:
            await asyncio.gather(*app.state.background_tasks, return_exceptions=True)
        await engine.dispose()


def spawn_background_task(app: "FastAPI", coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    app.state.background_tasks.add(task)
    task.add_done_callback(app.state.background_tasks.discard)
    return task
