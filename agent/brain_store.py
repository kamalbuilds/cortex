"""Cortex company brain: disk-backed proposed/approved memory nodes."""

from __future__ import annotations

import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from agent.persist import load_store, save_store

NodeType = Literal["decision", "sop", "fact", "risk", "commitment"]
NodeStatus = Literal["proposed", "approved", "rejected"]


@dataclass
class BrainNode:
    node_id: str
    node_type: NodeType
    title: str
    markdown: str
    status: NodeStatus
    channel_id: str
    thread_ts: str
    user_id: str
    evidence_summary: str = ""
    canvas_id: str | None = None
    created_at: float = field(default_factory=time.time)
    approved_at: float | None = None

    def to_public_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if len(d.get("markdown") or "") > 800:
            d["markdown_preview"] = d["markdown"][:800] + "…"
            del d["markdown"]
        return d


class BrainStore:
    def __init__(self, ttl_seconds: int = 30 * 86400, max_items: int = 500):
        self._ttl_seconds = ttl_seconds
        self._max_items = max_items

    def _all(self) -> dict[str, BrainNode]:
        raw = load_store().get("brain") or {}
        out: dict[str, BrainNode] = {}
        now = time.time()
        for k, v in raw.items():
            try:
                node = BrainNode(**v)
            except TypeError:
                continue
            # Keep approved forever within file; expire old proposed/rejected
            if (
                node.status != "approved"
                and now - node.created_at > self._ttl_seconds
            ):
                continue
            out[k] = node
        return out

    def _write(self, items: dict[str, BrainNode]) -> None:
        if len(items) > self._max_items:
            removable = sorted(
                (n for n in items.values() if n.status != "approved"),
                key=lambda n: n.created_at,
            )
            for n in removable:
                if len(items) <= self._max_items:
                    break
                items.pop(n.node_id, None)
        data = load_store()
        data["brain"] = {k: asdict(v) for k, v in items.items()}
        save_store(data)

    def put(
        self,
        *,
        node_type: NodeType,
        title: str,
        markdown: str,
        channel_id: str,
        thread_ts: str,
        user_id: str,
        evidence_summary: str = "",
        status: NodeStatus = "proposed",
        node_id: str | None = None,
    ) -> BrainNode:
        node_id = node_id or secrets.token_urlsafe(8)
        node = BrainNode(
            node_id=node_id,
            node_type=node_type,
            title=title.strip()[:120],
            markdown=markdown,
            status=status,
            channel_id=channel_id,
            thread_ts=thread_ts,
            user_id=user_id,
            evidence_summary=evidence_summary.strip()[:1000],
            approved_at=time.time() if status == "approved" else None,
        )
        items = self._all()
        items[node_id] = node
        self._write(items)
        return node

    def get(self, node_id: str) -> BrainNode | None:
        return self._all().get(node_id)

    def approve(self, node_id: str, canvas_id: str | None = None) -> BrainNode | None:
        items = self._all()
        node = items.get(node_id)
        if not node or node.status != "proposed":
            return None
        node.status = "approved"
        node.approved_at = time.time()
        if canvas_id:
            node.canvas_id = canvas_id
        items[node_id] = node
        self._write(items)
        return node

    def force_approve(
        self, node_id: str, canvas_id: str | None = None
    ) -> BrainNode | None:
        items = self._all()
        node = items.get(node_id)
        if not node:
            return None
        node.status = "approved"
        node.approved_at = time.time()
        if canvas_id:
            node.canvas_id = canvas_id
        items[node_id] = node
        self._write(items)
        return node

    def reject(self, node_id: str) -> BrainNode | None:
        items = self._all()
        node = items.get(node_id)
        if not node:
            return None
        node.status = "rejected"
        items[node_id] = node
        self._write(items)
        return node

    def list_nodes(
        self,
        *,
        status: NodeStatus | None = None,
        node_type: NodeType | None = None,
        limit: int = 20,
    ) -> list[BrainNode]:
        items = list(self._all().values())
        if status:
            items = [n for n in items if n.status == status]
        if node_type:
            items = [n for n in items if n.node_type == node_type]
        items.sort(key=lambda n: n.created_at, reverse=True)
        return items[:limit]

    def summary_for_agent(self, limit: int = 15) -> str:
        approved = self.list_nodes(status="approved", limit=limit)
        proposed = self.list_nodes(status="proposed", limit=5)
        if not approved and not proposed:
            return "Company brain is empty. Propose decisions, SOPs, or facts after search."
        lines = ["## Company brain (approved memory)"]
        if not approved:
            lines.append("_No approved nodes yet._")
        for n in approved:
            lines.append(
                f"- [{n.node_type}] **{n.title}** (`{n.node_id}`) "
                f"{'canvas=' + n.canvas_id if n.canvas_id else ''}\n"
                f"  {n.evidence_summary or n.markdown[:200]}"
            )
        if proposed:
            lines.append("\n## Pending human approval")
            for n in proposed:
                lines.append(f"- [{n.node_type}] **{n.title}** (`{n.node_id}`)")
        return "\n".join(lines)

    def stats(self) -> dict[str, int]:
        nodes = list(self._all().values())
        return {
            "total": len(nodes),
            "proposed": sum(1 for n in nodes if n.status == "proposed"),
            "approved": sum(1 for n in nodes if n.status == "approved"),
            "rejected": sum(1 for n in nodes if n.status == "rejected"),
            "decisions": sum(1 for n in nodes if n.node_type == "decision"),
            "sops": sum(1 for n in nodes if n.node_type == "sop"),
        }


brain_store = BrainStore()
