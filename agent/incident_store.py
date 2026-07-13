"""War Room incident state machine + timeline, disk-backed via persist store."""

from __future__ import annotations

import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from agent.persist import load_store, save_store

IncidentStatus = Literal[
    "open",
    "investigating",
    "identified",
    "monitoring",
    "resolved",
]

# Legal forward transitions. Same status is always allowed (idempotent).
_TRANSITIONS: dict[str, set[str]] = {
    "open": {"open", "investigating", "identified", "monitoring", "resolved"},
    "investigating": {
        "investigating",
        "identified",
        "monitoring",
        "resolved",
    },
    "identified": {"identified", "monitoring", "resolved"},
    "monitoring": {"monitoring", "resolved"},
    "resolved": {"resolved"},
}


@dataclass
class TimelineEntry:
    entry_id: str
    kind: str  # note | status | action | evidence | runbook | system
    text: str
    user_id: str = ""
    ts: float = field(default_factory=time.time)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Incident:
    incident_id: str
    summary: str
    severity: str
    service: str
    status: IncidentStatus
    channel_id: str = ""
    channel_name: str = ""
    opened_by: str = ""
    opened_at: float = field(default_factory=time.time)
    resolved_at: float | None = None
    deps: list[str] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    runbook_markdown: str = ""
    status_markdown: str = ""
    runbook_node_id: str | None = None
    status_node_id: str | None = None
    evidence_tier: str = "insufficient"
    source_mode: str = "channel-history fallback"
    commander_id: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if len(d.get("runbook_markdown") or "") > 800:
            d["runbook_markdown_preview"] = d["runbook_markdown"][:800] + "…"
            del d["runbook_markdown"]
        if len(d.get("status_markdown") or "") > 800:
            d["status_markdown_preview"] = d["status_markdown"][:800] + "…"
            del d["status_markdown"]
        return d


class IncidentStore:
    def __init__(self, ttl_seconds: int = 90 * 86400, max_items: int = 300):
        self._ttl_seconds = ttl_seconds
        self._max_items = max_items

    def _all(self) -> dict[str, Incident]:
        raw = load_store().get("incidents") or {}
        out: dict[str, Incident] = {}
        now = time.time()
        for k, v in raw.items():
            try:
                item = Incident(**v)
            except TypeError:
                continue
            # Keep open incidents; expire only long-resolved ones past TTL.
            if (
                item.status == "resolved"
                and item.resolved_at
                and now - item.resolved_at > self._ttl_seconds
            ):
                continue
            out[k] = item
        return out

    def _write(self, items: dict[str, Incident]) -> None:
        if len(items) > self._max_items:
            removable = sorted(
                (i for i in items.values() if i.status == "resolved"),
                key=lambda i: i.resolved_at or i.opened_at,
            )
            for inc in removable:
                if len(items) <= self._max_items:
                    break
                items.pop(inc.incident_id, None)
        data = load_store()
        data["incidents"] = {k: asdict(v) for k, v in items.items()}
        save_store(data)

    def create(
        self,
        *,
        summary: str,
        severity: str = "sev2",
        service: str = "unknown",
        deps: list[str] | None = None,
        opened_by: str = "",
        channel_id: str = "",
        channel_name: str = "",
        incident_id: str | None = None,
        status: IncidentStatus = "open",
    ) -> Incident:
        incident_id = incident_id or secrets.token_urlsafe(8)
        entry = TimelineEntry(
            entry_id=secrets.token_urlsafe(6),
            kind="system",
            text=f"Incident opened: {summary.strip()[:200]}",
            user_id=opened_by,
            meta={"severity": severity, "service": service},
        )
        inc = Incident(
            incident_id=incident_id,
            summary=summary.strip()[:500],
            severity=(severity or "sev2").lower().strip()[:16],
            service=(service or "unknown").strip()[:64],
            status=status,
            channel_id=channel_id,
            channel_name=channel_name,
            opened_by=opened_by,
            deps=list(deps or []),
            timeline=[asdict(entry)],
            commander_id=opened_by,
        )
        items = self._all()
        items[incident_id] = inc
        self._write(items)
        return inc

    def get(self, incident_id: str) -> Incident | None:
        return self._all().get(incident_id)

    def get_by_channel(self, channel_id: str) -> Incident | None:
        if not channel_id:
            return None
        matches = [
            i for i in self._all().values() if i.channel_id == channel_id
        ]
        if not matches:
            return None
        matches.sort(key=lambda i: i.opened_at, reverse=True)
        return matches[0]

    def update(self, incident_id: str, **fields: Any) -> Incident | None:
        items = self._all()
        inc = items.get(incident_id)
        if not inc:
            return None
        for key, value in fields.items():
            if hasattr(inc, key) and key != "incident_id":
                setattr(inc, key, value)
        items[incident_id] = inc
        self._write(items)
        return inc

    def can_transition(self, current: str, new_status: str) -> bool:
        allowed = _TRANSITIONS.get(current, set())
        return new_status in allowed

    def transition(
        self,
        incident_id: str,
        new_status: IncidentStatus,
        *,
        user_id: str = "",
        note: str = "",
    ) -> Incident | None:
        items = self._all()
        inc = items.get(incident_id)
        if not inc:
            return None
        if not self.can_transition(inc.status, new_status):
            return None
        prev = inc.status
        inc.status = new_status
        if new_status == "resolved":
            inc.resolved_at = time.time()
        entry = TimelineEntry(
            entry_id=secrets.token_urlsafe(6),
            kind="status",
            text=note
            or f"Status {prev} → {new_status}",
            user_id=user_id,
            meta={"from": prev, "to": new_status},
        )
        inc.timeline.append(asdict(entry))
        items[incident_id] = inc
        self._write(items)
        return inc

    def append_timeline(
        self,
        incident_id: str,
        *,
        kind: str,
        text: str,
        user_id: str = "",
        meta: dict[str, Any] | None = None,
    ) -> Incident | None:
        items = self._all()
        inc = items.get(incident_id)
        if not inc:
            return None
        entry = TimelineEntry(
            entry_id=secrets.token_urlsafe(6),
            kind=kind,
            text=text.strip()[:2000],
            user_id=user_id,
            meta=meta or {},
        )
        inc.timeline.append(asdict(entry))
        items[incident_id] = inc
        self._write(items)
        return inc

    def append_runbook(
        self,
        incident_id: str,
        bullet: str,
        *,
        user_id: str = "",
        permalink: str = "",
    ) -> Incident | None:
        items = self._all()
        inc = items.get(incident_id)
        if not inc:
            return None
        line = f"- {bullet.strip()}"
        if permalink:
            line += f" ([source]({permalink}))"
        if inc.runbook_markdown:
            inc.runbook_markdown = inc.runbook_markdown.rstrip() + "\n" + line
        else:
            inc.runbook_markdown = f"# Runbook\n\n{line}"
        entry = TimelineEntry(
            entry_id=secrets.token_urlsafe(6),
            kind="runbook",
            text=bullet.strip()[:500],
            user_id=user_id,
            meta={"permalink": permalink},
        )
        inc.timeline.append(asdict(entry))
        items[incident_id] = inc
        self._write(items)
        return inc

    def list_open(self, limit: int = 20) -> list[Incident]:
        items = [
            i
            for i in self._all().values()
            if i.status != "resolved"
        ]
        items.sort(key=lambda i: i.opened_at, reverse=True)
        return items[:limit]

    def list_all(self, limit: int = 50) -> list[Incident]:
        items = list(self._all().values())
        items.sort(key=lambda i: i.opened_at, reverse=True)
        return items[:limit]

    def stats(self) -> dict[str, int]:
        items = list(self._all().values())
        return {
            "total": len(items),
            "open": sum(1 for i in items if i.status == "open"),
            "investigating": sum(
                1 for i in items if i.status == "investigating"
            ),
            "identified": sum(1 for i in items if i.status == "identified"),
            "monitoring": sum(1 for i in items if i.status == "monitoring"),
            "resolved": sum(1 for i in items if i.status == "resolved"),
        }


incident_store = IncidentStore()
