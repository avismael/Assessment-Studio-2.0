"""In-process per-assignment WebSocket fan-out.

The hub is deliberately process local. REST is the source of truth, so a
restart, a lost frame or a second worker only forces the client to refetch.
Cross-instance fan-out is deferred until Redis is part of the deployment.
"""

import asyncio
import threading
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(eq=False)
class Subscriber:
    token_digest: bytes
    tenant_id: UUID
    user_id: UUID
    loop: asyncio.AbstractEventLoop | None = None
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)


class Hub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[UUID, set[Subscriber]] = {}

    def subscribe(self, assignment_id: UUID, subscriber: Subscriber) -> None:
        with self._lock:
            self._subscribers.setdefault(assignment_id, set()).add(subscriber)

    def unsubscribe(self, assignment_id: UUID, subscriber: Subscriber) -> None:
        with self._lock:
            group = self._subscribers.get(assignment_id)
            if group is None:
                return
            group.discard(subscriber)
            if not group:
                self._subscribers.pop(assignment_id, None)

    def publish(self, assignment_id: UUID, frame: dict) -> None:
        with self._lock:
            group = tuple(self._subscribers.get(assignment_id, ()))
        for subscriber in group:
            loop = subscriber.loop
            if loop is None or not loop.is_running():
                continue
            try:
                loop.call_soon_threadsafe(subscriber.queue.put_nowait, frame)
            except RuntimeError:
                # The socket closed between the snapshot and this emit.
                continue
