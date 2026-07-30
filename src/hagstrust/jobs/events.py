"""In-process pub/sub for job progress events.

The runner publishes a `JobEvent` on every status/metadata change. A
WebSocket endpoint subscribes per job_id and streams events to the
frontend. Subscribers that fall behind have their oldest events
dropped silently — losing intermediate progress is acceptable; the
frontend re-syncs from the polled status if WS reconnects.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class JobEvent:
    job_id: uuid.UUID
    status: str
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "job.update",
            "job_id": str(self.job_id),
            "status": self.status,
            "metadata": dict(self.metadata),
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class JobEventBus:
    def __init__(self, queue_size: int = 64) -> None:
        self._subscribers: dict[uuid.UUID, set[asyncio.Queue[JobEvent]]] = defaultdict(set)
        self._queue_size = queue_size
        self._lock = asyncio.Lock()

    async def subscribe(self, job_id: uuid.UUID) -> asyncio.Queue[JobEvent]:
        queue: asyncio.Queue[JobEvent] = asyncio.Queue(maxsize=self._queue_size)
        async with self._lock:
            self._subscribers[job_id].add(queue)
        return queue

    async def unsubscribe(self, job_id: uuid.UUID, queue: asyncio.Queue[JobEvent]) -> None:
        async with self._lock:
            self._subscribers[job_id].discard(queue)
            if not self._subscribers[job_id]:
                del self._subscribers[job_id]

    async def publish(self, event: JobEvent) -> None:
        async with self._lock:
            queues = list(self._subscribers.get(event.job_id, ()))
        for queue in queues:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass
