"""Data Desk NL → SQL → verified execution pipeline."""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from agent.datadesk.executor import QueryResult, execute_query
from agent.datadesk.query_store import query_store
from agent.datadesk.schema import get_schema_summary, introspect_schema, known_identifiers
from agent.datadesk.sql_guard import validate_and_guard

logger = logging.getLogger(__name__)

DEFAULT_AS_OF = date(2026, 7, 14)


@dataclass
class PipelineResult:
    text: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    sql: str = ""
    row_count: int = 0
    query_id: str | None = None
    refused: bool = False
    assumptions: list[str] = field(default_factory=list)


def as_of_date() -> date:
    env = os.environ.get("DATADESK_AS_OF")
    if env:
        return date.fromisoformat(env)
    return DEFAULT_AS_OF


def format_schema_text(path: Path | None = None) -> str:
    return get_schema_summary(path)


def last_full_week_bounds(today: date | None = None) -> tuple[date, date]:
    """Return [monday, sunday] for the last completed ISO week."""
    today = today or as_of_date()
    # Monday of current week
    this_monday = today - timedelta(days=today.weekday())
    last_monday = this_monday - timedelta(days=7)
    last_sunday = last_monday + timedelta(days=6)
    return last_monday, last_sunday


def week_before_bounds(today: date | None = None) -> tuple[date, date]:
    last_mon, _ = last_full_week_bounds(today)
    mon = last_mon - timedelta(days=7)
    sun = mon + timedelta(days=6)
    return mon, sun


def _table_block(columns: list[str], rows: list[list[Any]], max_rows: int = 15) -> str:
    """Monospace table for Slack mrkdwn code block."""
    if not columns:
        return "(no columns)"
    display = rows[:max_rows]
    str_rows: list[list[str]] = []
    headers = [str(c) for c in columns]
    for row in display:
        cells = []
        for v in row:
            if v is None:
                cells.append("")
            elif isinstance(v, float):
                cells.append(f"{v:,.2f}")
            else:
                cells.append(str(v))
        str_rows.append(cells)

    widths = [len(h) for h in headers]
    for r in str_rows:
        for i, cell in enumerate(r):
            if i < len(widths):
                widths[i] = max(widths[i], len(cell))

    def fmt(cells: list[str]) -> str:
        return " | ".join(c.ljust(widths[i]) for i, c in enumerate(cells))

    lines = [fmt(headers), "-+-".join("-" * w for w in widths)]
    for r in str_rows:
        # pad short rows
        while len(r) < len(headers):
            r.append("")
        lines.append(fmt(r[: len(headers)]))
    if len(rows) > max_rows:
        lines.append(f"... ({len(rows) - max_rows} more rows)")
    return "\n".join(lines)


def _build_blocks(
    *,
    summary: str,
    sql: str,
    columns: list[str],
    rows: list[list[Any]],
    row_count: int,
    elapsed_ms: float,
    assumptions: list[str],
    query_id: str,
    refused: bool = False,
) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "Data Desk", "emoji": True},
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": summary},
        },
    ]
    if assumptions:
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*Assumptions*\n"
                    + "\n".join(f"• {a}" for a in assumptions),
                },
            }
        )
    if not refused and columns:
        table_txt = _table_block(columns, rows)
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Result* ({row_count} row(s), {elapsed_ms:.0f} ms)\n```{table_txt}```",
                },
            }
        )
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": (
                            f"Verified query · `query_id={query_id}` · "
                            "number re-derived from warehouse, not memory"
                        ),
                    }
                ],
            }
        )
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {
                            "type": "plain_text",
                            "text": "Show SQL",
                            "emoji": True,
                        },
                        "action_id": "datadesk_show_sql",
                        "value": query_id,
                    },
                    {
                        "type": "button",
                        "text": {
                            "type": "plain_text",
                            "text": "Save to Canvas",
                            "emoji": True,
                        },
                        "style": "primary",
                        "action_id": "datadesk_save_query_canvas",
                        "value": query_id,
                    },
                ],
            }
        )
    return blocks


def _template_sql(question: str, today: date | None = None) -> tuple[str, list[str]] | None:
    """Deterministic SQL for common demo patterns when OpenRouter is unavailable."""
    today = today or as_of_date()
    q = question.lower().strip()

    last_mon, last_sun = last_full_week_bounds(today)
    prev_mon, prev_sun = week_before_bounds(today)

    edge = "edge" in q
    revenue = any(w in q for w in ("revenue", "sales", "amount", "billed", "invoice"))
    last_week = any(
        p in q
        for p in ("last week", "past week", "previous week", "this past week")
    )
    vs_prior = any(
        p in q
        for p in (
            "vs",
            "versus",
            "compared",
            "week before",
            "prior week",
            "previous week",
            "wow",
        )
    )
    total = any(w in q for w in ("total", "sum", "how much", "what was", "what's"))

    assumptions: list[str] = []

    # Edge revenue last week vs week before (primary demo)
    if edge and revenue and (last_week or vs_prior):
        assumptions = [
            f"'last week' → {last_mon.isoformat()} .. {last_sun.isoformat()} (issued_at)",
            f"'week before' → {prev_mon.isoformat()} .. {prev_sun.isoformat()}",
            "revenue = SUM(amount_usd) where status = 'paid' and product = 'Edge'",
        ]
        sql = f"""
SELECT
  week_label,
  week_start,
  week_end,
  ROUND(SUM(amount_usd), 2) AS revenue_usd,
  COUNT(*) AS invoice_count
FROM (
  SELECT
    'last_week' AS week_label,
    DATE '{last_mon.isoformat()}' AS week_start,
    DATE '{last_sun.isoformat()}' AS week_end,
    amount_usd
  FROM invoices
  WHERE product = 'Edge'
    AND status = 'paid'
    AND issued_at BETWEEN DATE '{last_mon.isoformat()}' AND DATE '{last_sun.isoformat()}'
  UNION ALL
  SELECT
    'week_before' AS week_label,
    DATE '{prev_mon.isoformat()}' AS week_start,
    DATE '{prev_sun.isoformat()}' AS week_end,
    amount_usd
  FROM invoices
  WHERE product = 'Edge'
    AND status = 'paid'
    AND issued_at BETWEEN DATE '{prev_mon.isoformat()}' AND DATE '{prev_sun.isoformat()}'
)
GROUP BY 1, 2, 3
ORDER BY week_start
""".strip()
        return sql, assumptions

    # Edge revenue last week only
    if edge and revenue and last_week:
        assumptions = [
            f"'last week' → {last_mon.isoformat()} .. {last_sun.isoformat()}",
            "revenue = SUM(amount_usd) where status = 'paid' and product = 'Edge'",
        ]
        sql = f"""
SELECT
  ROUND(SUM(amount_usd), 2) AS edge_revenue_usd,
  COUNT(*) AS invoice_count,
  DATE '{last_mon.isoformat()}' AS week_start,
  DATE '{last_sun.isoformat()}' AS week_end
FROM invoices
WHERE product = 'Edge'
  AND status = 'paid'
  AND issued_at BETWEEN DATE '{last_mon.isoformat()}' AND DATE '{last_sun.isoformat()}'
""".strip()
        return sql, assumptions

    # Total paid revenue (all products)
    if revenue and total and not edge:
        assumptions = [
            "revenue = SUM(amount_usd) where status = 'paid' (all products)",
        ]
        sql = """
SELECT
  product,
  ROUND(SUM(amount_usd), 2) AS revenue_usd,
  COUNT(*) AS invoice_count
FROM invoices
WHERE status = 'paid'
GROUP BY product
ORDER BY revenue_usd DESC
""".strip()
        return sql, assumptions

    # How many invoices / accounts
    if "how many" in q and "invoice" in q:
        assumptions = ["Counting all rows in invoices"]
        return "SELECT COUNT(*) AS invoice_count FROM invoices", assumptions

    if "how many" in q and "account" in q:
        assumptions = ["Counting active accounts (is_active = true)"]
        return (
            "SELECT COUNT(*) AS active_accounts FROM accounts WHERE is_active = true",
            assumptions,
        )

    # Top accounts by Edge revenue
    if edge and ("top" in q or "biggest" in q or "largest" in q):
        assumptions = [
            "Top accounts by paid Edge amount_usd (all time in warehouse)",
        ]
        sql = """
SELECT
  a.account_name,
  a.plan,
  a.region,
  ROUND(SUM(i.amount_usd), 2) AS edge_revenue_usd,
  COUNT(*) AS invoices
FROM invoices i
JOIN accounts a ON a.account_id = i.account_id
WHERE i.product = 'Edge' AND i.status = 'paid'
GROUP BY 1, 2, 3
ORDER BY edge_revenue_usd DESC
""".strip()
        return sql, assumptions

    # Product breakdown
    if "product" in q and (revenue or "breakdown" in q or "by product" in q):
        assumptions = ["Paid invoice revenue grouped by product"]
        sql = """
SELECT
  product,
  ROUND(SUM(amount_usd), 2) AS revenue_usd,
  COUNT(*) AS invoice_count
FROM invoices
WHERE status = 'paid'
GROUP BY product
ORDER BY revenue_usd DESC
""".strip()
        return sql, assumptions

    return None


def _openrouter_sql(question: str, schema_text: str, today: date) -> tuple[str, list[str]] | None:
    """Generate SQL via OpenRouter when OPENROUTER_API_KEY is set."""
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return None

    model = os.environ.get("DATADESK_MODEL") or os.environ.get(
        "LEDGER_MODEL", "openai/gpt-4o-mini"
    )
    last_mon, last_sun = last_full_week_bounds(today)
    prev_mon, prev_sun = week_before_bounds(today)

    system = f"""You are Data Desk, a careful NL-to-SQL translator for DuckDB.
Return ONLY valid JSON: {{"sql": "...", "assumptions": ["..."]}}

Rules:
- Only SELECT or WITH ... SELECT. Never write/DDL.
- Use ONLY tables/columns from the schema below.
- Prefer status = 'paid' when the user says revenue.
- Relative dates: today is {today.isoformat()}.
  last week = {last_mon.isoformat()} .. {last_sun.isoformat()}
  week before = {prev_mon.isoformat()} .. {prev_sun.isoformat()}
- Use issued_at for invoice date filters unless asked about paid_at.
- Do not invent columns. If unanswerable, return {{"sql": null, "assumptions": [], "refuse_reason": "..."}}

Schema:
{schema_text}
"""
    try:
        from openai import OpenAI

        client = OpenAI(
            api_key=api_key,
            base_url=os.environ.get("OPENAI_BASE_URL", "https://openrouter.ai/api/v1"),
        )
        resp = client.chat.completions.create(
            model=model,
            temperature=0,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": question},
            ],
            response_format={"type": "json_object"},
        )
        content = (resp.choices[0].message.content or "").strip()
        data = json.loads(content)
        sql = data.get("sql")
        if not sql:
            return None
        assumptions = list(data.get("assumptions") or [])
        return str(sql), assumptions
    except Exception:
        logger.exception("OpenRouter SQL generation failed; falling back to templates")
        return None


_SQL_IDENT = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b")
# Keywords / functions to ignore when checking identifiers against schema
_SQL_NOISE = {
    "select",
    "from",
    "where",
    "and",
    "or",
    "not",
    "in",
    "on",
    "join",
    "left",
    "right",
    "inner",
    "outer",
    "full",
    "cross",
    "group",
    "by",
    "order",
    "asc",
    "desc",
    "limit",
    "offset",
    "as",
    "with",
    "case",
    "when",
    "then",
    "else",
    "end",
    "sum",
    "count",
    "avg",
    "min",
    "max",
    "round",
    "coalesce",
    "cast",
    "date",
    "between",
    "like",
    "is",
    "null",
    "true",
    "false",
    "distinct",
    "having",
    "union",
    "all",
    "exists",
    "over",
    "partition",
    "row",
    "rows",
    "interval",
    "extract",
    "year",
    "month",
    "day",
    "week",
    "desc",
    "asc",
    "week_label",
    "week_start",
    "week_end",
    "revenue_usd",
    "invoice_count",
    "edge_revenue_usd",
    "active_accounts",
    "last_week",
    "week_before",
}


def validate_sql_against_schema(sql: str, path: Path | None = None) -> str | None:
    """Return error string if SQL references unknown tables; None if ok.

    Column check is best-effort (aliases make full static analysis hard).
    Unknown base tables always fail.
    """
    tables, _cols = known_identifiers(path)
    # Pull table-like tokens after FROM / JOIN
    table_refs = re.findall(
        r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)",
        sql,
        flags=re.IGNORECASE,
    )
    unknown = sorted({t for t in table_refs if t.lower() not in {x.lower() for x in tables}})
    if unknown:
        return (
            f"Unknown table(s): {', '.join(unknown)}. "
            f"Available: {', '.join(sorted(tables))}"
        )
    return None


def _refusal_result(question: str, reason: str) -> PipelineResult:
    try:
        schema = introspect_schema()
        table_list = ", ".join(schema["table_names"]) or "(none)"
        col_bits = []
        for t in schema["tables"]:
            cols = ", ".join(c["name"] for c in t["columns"][:8])
            col_bits.append(f"• `{t['name']}`: {cols}")
        schema_lines = "\n".join(col_bits) if col_bits else "• (empty warehouse)"
    except Exception:
        table_list = "accounts, invoices"
        schema_lines = "• `accounts`, `invoices` (seed warehouse)"

    summary = (
        f":no_entry_sign: *Cannot answer from this warehouse*\n"
        f"{reason}\n\n"
        f"*Connected tables:* {table_list}\n"
        f"{schema_lines}\n\n"
        f"_Try: Edge revenue last week vs the week before, or product revenue breakdown._"
    )
    blocks = _build_blocks(
        summary=summary,
        sql="",
        columns=[],
        rows=[],
        row_count=0,
        elapsed_ms=0,
        assumptions=[],
        query_id="refused",
        refused=True,
    )
    return PipelineResult(
        text=summary,
        blocks=blocks,
        refused=True,
    )


def _looks_unanswerable(question: str) -> str | None:
    q = question.lower()
    # Topics clearly outside accounts/invoices seed schema
    foreign = [
        ("nps", "NPS / survey scores"),
        ("net promoter", "NPS / survey scores"),
        ("csat", "CSAT scores"),
        ("employee", "employee / HR data"),
        ("salary", "compensation data"),
        ("headcount", "headcount data"),
        ("stock price", "market data"),
        ("churn rate", "explicit churn-rate metrics (use invoices/accounts proxies instead)"),
    ]
    for needle, label in foreign:
        if needle in q:
            return f"This warehouse has no column for {label}."
    return None


def ask(
    question: str,
    *,
    channel_id: str = "",
    user_id: str = "",
    path: Path | None = None,
    today: date | None = None,
) -> PipelineResult:
    """Answer a business-metric question with real SQL against DuckDB."""
    question = (question or "").strip()
    if not question:
        return _refusal_result(
            question,
            "Empty question. Try `/datadesk ask what was Edge revenue last week?`",
        )

    refuse = _looks_unanswerable(question)
    if refuse:
        return _refusal_result(question, refuse)

    today = today or as_of_date()
    try:
        schema_text = get_schema_summary(path)
    except FileNotFoundError as e:
        return _refusal_result(question, str(e))

    generated: tuple[str, list[str]] | None = None
    if os.environ.get("OPENROUTER_API_KEY"):
        generated = _openrouter_sql(question, schema_text, today)
    if generated is None:
        generated = _template_sql(question, today)

    if generated is None:
        return _refusal_result(
            question,
            "Could not map that question to SQL against the connected schema. "
            "Ask about invoices, products (Edge/Core/Atlas/Pulse/Beacon), accounts, "
            "or paid revenue over a date range.",
        )

    sql, assumptions = generated
    schema_err = validate_sql_against_schema(sql, path)
    if schema_err:
        return _refusal_result(question, schema_err)

    guard = validate_and_guard(sql)
    if not guard.ok:
        return _refusal_result(question, guard.error or "SQL rejected by guard")

    result: QueryResult = execute_query(guard.sql, path=path)
    if not result.ok:
        return _refusal_result(
            question,
            f"Query failed: {result.error}",
        )

    # Human summary from real rows
    summary = _summarize(question, result, assumptions)
    qid = query_store.put(
        question=question,
        sql=result.sql,
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        assumptions=assumptions,
        text_summary=summary,
        channel_id=channel_id,
        user_id=user_id,
    )
    blocks = _build_blocks(
        summary=summary,
        sql=result.sql,
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        elapsed_ms=result.elapsed_ms,
        assumptions=assumptions,
        query_id=qid,
    )
    return PipelineResult(
        text=summary,
        blocks=blocks,
        sql=result.sql,
        row_count=result.row_count,
        query_id=qid,
        assumptions=assumptions,
    )


def _summarize(question: str, result: QueryResult, assumptions: list[str]) -> str:
    cols = result.columns
    rows = result.rows
    if not rows:
        return (
            f"*Answer:* No matching rows for _{question}_\n"
            f"Query returned 0 rows (SQL available via Show SQL)."
        )

    # Common shapes: single aggregate, or week comparison
    if len(rows) == 1 and len(cols) >= 1:
        parts = []
        for c, v in zip(cols, rows[0]):
            if isinstance(v, float):
                parts.append(f"*{c}* = `{v:,.2f}`")
            else:
                parts.append(f"*{c}* = `{v}`")
        return "*Answer:* " + " · ".join(parts)

    # week_label / period style comparison (template + OpenRouter shapes)
    label_col = next(
        (c for c in ("week_label", "period", "week", "label") if c in cols),
        None,
    )
    rev_col = next(
        (
            c
            for c in (
                "revenue_usd",
                "revenue",
                "edge_revenue_usd",
                "amount_usd",
                "total",
            )
            if c in cols
        ),
        None,
    )
    if label_col and rev_col and len(rows) >= 2:
        idx_label = cols.index(label_col)
        idx_rev = cols.index(rev_col)
        by_week = {str(r[idx_label]).lower(): r[idx_rev] for r in rows}

        def _pick(*keys: str):
            for k in keys:
                if k in by_week:
                    return by_week[k]
            # fuzzy: any key containing last_week / week_before
            for key, val in by_week.items():
                for k in keys:
                    if k in key.replace(" ", "_"):
                        return val
            return None

        last_v = _pick("last_week", "last week")
        prev_v = _pick("week_before", "previous_week", "prior_week", "week before")
        if last_v is not None and prev_v is not None:
            try:
                delta = float(last_v) - float(prev_v)
                pct = (delta / float(prev_v) * 100.0) if float(prev_v) else 0.0
                return (
                    f"*Answer:* Edge paid revenue *last week* = `${float(last_v):,.2f}` "
                    f"vs *week before* = `${float(prev_v):,.2f}` "
                    f"(Δ `${delta:,.2f}`, {pct:+.1f}%)"
                )
            except (TypeError, ValueError):
                pass

    return (
        f"*Answer:* {result.row_count} row(s) for _{question}_. "
        "See table below (every number from the executed SQL)."
    )
