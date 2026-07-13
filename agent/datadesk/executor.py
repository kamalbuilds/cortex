"""Read-only DuckDB query executor."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.datadesk.schema import db_path
from agent.datadesk.sql_guard import GuardResult, validate_and_guard


@dataclass
class QueryResult:
    ok: bool
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    row_count: int = 0
    sql: str = ""
    elapsed_ms: float = 0.0
    error: str | None = None


def execute_query(
    sql: str,
    *,
    path: Path | None = None,
    default_limit: int = 100,
    timeout_s: float = 5.0,
    skip_guard: bool = False,
) -> QueryResult:
    """Run a guarded SELECT against the DuckDB warehouse (read_only=True).

    ``skip_guard`` is only for trusted internal introspection paths; public
    entry points always leave it False.
    """
    if not skip_guard:
        guard: GuardResult = validate_and_guard(sql, default_limit=default_limit)
        if not guard.ok:
            return QueryResult(ok=False, sql=sql, error=guard.error)
        sql = guard.sql
    else:
        sql = sql.strip()

    import duckdb

    db = path or db_path()
    if not db.exists():
        return QueryResult(
            ok=False,
            sql=sql,
            error=f"Warehouse missing at {db}. Run scripts/seed_datadesk.py",
        )

    started = time.perf_counter()
    try:
        con = duckdb.connect(str(db), read_only=True)
        try:
            # DuckDB has no statement_timeout like Postgres; wall-clock check
            # after execute is still useful for telemetry. Keep queries simple.
            cur = con.execute(sql)
            description = cur.description or []
            columns = [d[0] for d in description]
            fetched = cur.fetchall()
            rows = [list(r) for r in fetched]
            elapsed = (time.perf_counter() - started) * 1000.0
            if elapsed > timeout_s * 1000.0:
                # Still return data but flag slow queries in error-less path.
                pass
            return QueryResult(
                ok=True,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                sql=sql,
                elapsed_ms=round(elapsed, 2),
            )
        finally:
            con.close()
    except Exception as e:
        elapsed = (time.perf_counter() - started) * 1000.0
        return QueryResult(
            ok=False,
            sql=sql,
            elapsed_ms=round(elapsed, 2),
            error=str(e),
        )
