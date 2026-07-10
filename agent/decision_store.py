"""Pending Decision Records — disk-backed so button clicks survive reloads."""

from __future__ import annotations

import secrets
import time
from dataclasses import asdict, dataclass, field

from agent.persist import load_store, save_store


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
    def __init__(self, ttl_seconds: int = 86400, max_items: int = 200):
        self._ttl_seconds = ttl_seconds
        self._max_items = max_items

    def _all(self) -> dict[str, PendingDecision]:
        raw = load_store().get("decisions") or {}
        out: dict[str, PendingDecision] = {}
        now = time.time()
        for k, v in raw.items():
            try:
                item = PendingDecision(**v)
            except TypeError:
                continue
            if now - item.created_at > self._ttl_seconds:
                continue
            out[k] = item
        return out

    def _write(self, items: dict[str, PendingDecision]) -> None:
        data = load_store()
        # prune
        if len(items) > self._max_items:
            ordered = sorted(items.values(), key=lambda d: d.created_at)
            for drop in ordered[: len(items) - self._max_items]:
                items.pop(drop.decision_id, None)
        data["decisions"] = {k: asdict(v) for k, v in items.items()}
        save_store(data)

    def put(
        self,
        *,
        title: str,
        markdown: str,
        channel_id: str,
        thread_ts: str,
        user_id: str,
        decision_id: str | None = None,
    ) -> str:
        decision_id = decision_id or secrets.token_urlsafe(8)
        items = self._all()
        items[decision_id] = PendingDecision(
            decision_id=decision_id,
            title=title,
            markdown=markdown,
            channel_id=channel_id,
            thread_ts=thread_ts,
            user_id=user_id,
        )
        self._write(items)
        return decision_id

    def get(self, decision_id: str) -> PendingDecision | None:
        return self._all().get(decision_id)

    def pop(self, decision_id: str) -> PendingDecision | None:
        items = self._all()
        item = items.pop(decision_id, None)
        self._write(items)
        return item


decision_store = DecisionStore()
