"""In-memory store for pending Decision Records awaiting human confirmation.

Canvas writes and channel notifications require an explicit user click.
Nothing is persisted long-term; entries expire quickly so RTS privacy rules
are respected (we only keep the structured summary the agent already posted).
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field


@dataclass
class PendingDecision:
    decision_id: str
    title: str
    markdown: str
    channel_id: str
    thread_ts: str
    user_id: str
    created_at: float = field(default_factory=time.time)


class DecisionStore:
    def __init__(self, ttl_seconds: int = 3600, max_items: int = 200):
        self._store: dict[str, PendingDecision] = {}
        self._lock = threading.Lock()
        self._ttl_seconds = ttl_seconds
        self._max_items = max_items

    def put(
        self,
        *,
        title: str,
        markdown: str,
        channel_id: str,
        thread_ts: str,
        user_id: str,
    ) -> str:
        decision_id = secrets.token_urlsafe(8)
        with self._lock:
            self._cleanup()
            self._store[decision_id] = PendingDecision(
                decision_id=decision_id,
                title=title,
                markdown=markdown,
                channel_id=channel_id,
                thread_ts=thread_ts,
                user_id=user_id,
            )
            if len(self._store) > self._max_items:
                oldest = sorted(self._store.values(), key=lambda d: d.created_at)
                for item in oldest[: len(self._store) - self._max_items]:
                    self._store.pop(item.decision_id, None)
        return decision_id

    def get(self, decision_id: str) -> PendingDecision | None:
        with self._lock:
            self._cleanup()
            return self._store.get(decision_id)

    def pop(self, decision_id: str) -> PendingDecision | None:
        with self._lock:
            self._cleanup()
            return self._store.pop(decision_id, None)

    def _cleanup(self) -> None:
        now = time.time()
        expired = [
            k
            for k, v in self._store.items()
            if now - v.created_at > self._ttl_seconds
        ]
        for k in expired:
            del self._store[k]


decision_store = DecisionStore()
