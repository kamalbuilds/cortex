"""SQL guardrails: SELECT-only, single statement, inject LIMIT if missing."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Deny-list keywords that must never appear as SQL tokens (word boundaries).
_FORBIDDEN = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|"
    r"GRANT|REVOKE|ATTACH|DETACH|COPY|EXPORT|IMPORT|LOAD|INSTALL|"
    r"PRAGMA|CALL|EXECUTE|EXEC|MERGE|UPSERT|VACUUM|CHECKPOINT|"
    r"SET|RESET|BEGIN|COMMIT|ROLLBACK|TRANSACTION"
    r")\b",
    re.IGNORECASE,
)

_LIMIT_RE = re.compile(r"\bLIMIT\s+\d+\b", re.IGNORECASE)
_WITH_RE = re.compile(r"^\s*WITH\b", re.IGNORECASE)
_SELECT_RE = re.compile(r"^\s*SELECT\b", re.IGNORECASE)
# Strip trailing semicolon(s) / whitespace for single-statement check.
_TRAILING_SEMI = re.compile(r";+\s*$")
# Any remaining semicolon implies stacked statements.
_INNER_SEMI = re.compile(r";")
# Block comment / line comment that might hide a second statement.
_LINE_COMMENT = re.compile(r"--[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)

DEFAULT_LIMIT = 100


@dataclass
class GuardResult:
    ok: bool
    sql: str = ""
    error: str | None = None


def _strip_comments(sql: str) -> str:
    sql = _BLOCK_COMMENT.sub(" ", sql)
    sql = _LINE_COMMENT.sub(" ", sql)
    return sql


def validate_and_guard(
    sql: str,
    *,
    default_limit: int = DEFAULT_LIMIT,
) -> GuardResult:
    """Validate SQL is a single read-only SELECT (or WITH...SELECT).

    - Rejects empty input
    - Rejects multi-statement (inner semicolons after stripping trailing ;)
    - Rejects forbidden write/DDL/admin keywords
    - Requires leading SELECT or WITH
    - Injects LIMIT default_limit when no LIMIT present
    """
    if not sql or not str(sql).strip():
        return GuardResult(ok=False, error="Empty SQL")

    raw = str(sql).strip()
    # Remove a single trailing semicolon (common model habit).
    cleaned = _TRAILING_SEMI.sub("", raw).strip()
    no_comments = _strip_comments(cleaned)

    if _INNER_SEMI.search(no_comments):
        return GuardResult(
            ok=False,
            error="Multiple statements are not allowed (single SELECT only)",
        )

    if _FORBIDDEN.search(no_comments):
        match = _FORBIDDEN.search(no_comments)
        token = match.group(1).upper() if match else "FORBIDDEN"
        return GuardResult(
            ok=False,
            error=f"Forbidden keyword: {token}. Data Desk is read-only SELECT.",
        )

    if not (_SELECT_RE.search(no_comments) or _WITH_RE.search(no_comments)):
        return GuardResult(
            ok=False,
            error="Only SELECT / WITH ... SELECT statements are allowed",
        )

    # WITH queries must still be SELECT-shaped somewhere.
    if _WITH_RE.search(no_comments) and not re.search(
        r"\bSELECT\b", no_comments, re.IGNORECASE
    ):
        return GuardResult(
            ok=False,
            error="WITH clause must wrap a SELECT",
        )

    guarded = cleaned
    if not _LIMIT_RE.search(no_comments):
        # Inject LIMIT before trailing whitespace; keep original formatting body.
        guarded = f"{cleaned.rstrip()}\nLIMIT {int(default_limit)}"

    return GuardResult(ok=True, sql=guarded)


def is_select_only(sql: str) -> bool:
    return validate_and_guard(sql).ok
