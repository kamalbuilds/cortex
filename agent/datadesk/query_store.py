"""Disk-persist Data Desk query results for Canvas save / Show SQL expand."""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()

_DEFAULT = Path(__file__).resolve().parents[2] / ".data" / "datadesk_queries.json"


def store_path() -> Path:
    return Path(os.environ.get("DATADESK_QUERY_STORE", str(_DEFAULT)))


@dataclass
class StoredQuery:
    query_id: str
    question: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    assumptions: list[str] = field(default_factory=list)
    text_summary: str = ""
    channel_id: str = ""
    user_id: str = ""
    created_at: float = field(default_factory=time.time)

    def to_markdown(self) -> str:
        lines = [
            f"# Data Desk query",
            "",
            f"**Question:** {self.question}",
            "",
            f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(self.created_at))}",
            "",
            "## SQL",
            "```sql",
            self.sql.strip(),
            "```",
            "",
            f"**Rows returned:** {self.row_count}",
            "",
        ]
        if self.assumptions:
            lines.append("## Assumptions")
            for a in self.assumptions:
                lines.append(f"- {a}")
            lines.append("")
        if self.text_summary:
            lines.append("## Summary")
            lines.append(self.text_summary)
            lines.append("")
        lines.append("## Result table")
        if self.columns:
            lines.append("| " + " | ".join(str(c) for c in self.columns) + " |")
            lines.append("| " + " | ".join("---" for _ in self.columns) + " |")
            for row in self.rows[:50]:
                cells = []
                for v in row:
                    if v is None:
                        cells.append("")
                    elif isinstance(v, float):
                        cells.append(f"{v:,.2f}" if abs(v) >= 1 else f"{v:.4f}")
                    else:
                        cells.append(str(v).replace("|", "\\|"))
                lines.append("| " + " | ".join(cells) + " |")
        else:
            lines.append("_(empty)_")
        lines.append("")
        return "\n".join(lines)


class QueryStore:
    def __init__(self, ttl_seconds: int = 86400 * 7, max_items: int = 200):
        self._ttl_seconds = ttl_seconds
        self._max_items = max_items

    def _load(self) -> dict[str, Any]:
        path = store_path()
        with _LOCK:
            if not path.exists():
                return {}
            try:
                return json.loads(path.read_text())
            except Exception:
                return {}

    def _save(self, data: dict[str, Any]) -> None:
        path = store_path()
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2, default=str))
            tmp.replace(path)

    def put(
        self,
        *,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[list[Any]],
        row_count: int,
        assumptions: list[str] | None = None,
        text_summary: str = "",
        channel_id: str = "",
        user_id: str = "",
        query_id: str | None = None,
    ) -> str:
        query_id = query_id or secrets.token_urlsafe(8)
        data = self._load()
        now = time.time()
        # prune expired
        expired = [
            k
            for k, v in data.items()
            if now - float(v.get("created_at", 0)) > self._ttl_seconds
        ]
        for k in expired:
            data.pop(k, None)

        data[query_id] = asdict(
            StoredQuery(
                query_id=query_id,
                question=question,
                sql=sql,
                columns=columns,
                rows=rows,
                row_count=row_count,
                assumptions=list(assumptions or []),
                text_summary=text_summary,
                channel_id=channel_id,
                user_id=user_id,
            )
        )

        if len(data) > self._max_items:
            ordered = sorted(
                data.items(), key=lambda kv: float(kv[1].get("created_at", 0))
            )
            for drop_id, _ in ordered[: len(data) - self._max_items]:
                data.pop(drop_id, None)

        self._save(data)
        return query_id

    def get(self, query_id: str) -> StoredQuery | None:
        raw = self._load().get(query_id)
        if not raw:
            return None
        try:
            return StoredQuery(**raw)
        except TypeError:
            return None


query_store = QueryStore()
