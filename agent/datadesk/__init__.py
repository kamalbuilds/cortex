"""Data Desk: NL-to-SQL analytics over a read-only DuckDB warehouse."""

from agent.datadesk.pipeline import ask, format_schema_text
from agent.datadesk.schema import get_schema_summary, introspect_schema

__all__ = [
    "ask",
    "format_schema_text",
    "get_schema_summary",
    "introspect_schema",
]
