"""DuckDB schema introspection for Data Desk."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

DEFAULT_DB = (
    Path(__file__).resolve().parents[2] / ".data" / "datadesk.duckdb"
)


def db_path() -> Path:
    return Path(os.environ.get("DATADESK_DB_PATH", str(DEFAULT_DB)))


def _connect_ro(path: Path | None = None):
    import duckdb

    p = path or db_path()
    if not p.exists():
        raise FileNotFoundError(
            f"Data Desk warehouse not found at {p}. "
            "Run: python scripts/seed_datadesk.py"
        )
    return duckdb.connect(str(p), read_only=True)


@lru_cache(maxsize=4)
def introspect_schema(path_str: str | None = None) -> dict[str, Any]:
    """Return tables -> columns with types and optional table descriptions.

    Cached per path string. Call ``clear_schema_cache()`` after reseed.
    """
    path = Path(path_str) if path_str else db_path()
    con = _connect_ro(path)
    try:
        tables_rows = con.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'main'
              AND table_type = 'BASE TABLE'
              AND table_name NOT LIKE '\\_%' ESCAPE '\\'
            ORDER BY table_name
            """
        ).fetchall()

        descriptions: dict[str, str] = {}
        try:
            meta = con.execute(
                "SELECT table_name, description FROM _datadesk_meta"
            ).fetchall()
            descriptions = {r[0]: r[1] for r in meta}
        except Exception:
            pass

        tables: list[dict[str, Any]] = []
        for (table_name,) in tables_rows:
            cols = con.execute(
                """
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = 'main' AND table_name = ?
                ORDER BY ordinal_position
                """,
                [table_name],
            ).fetchall()
            tables.append(
                {
                    "name": table_name,
                    "description": descriptions.get(table_name, ""),
                    "columns": [
                        {
                            "name": c[0],
                            "type": c[1],
                            "nullable": (c[2] or "").upper() == "YES",
                        }
                        for c in cols
                    ],
                }
            )

        col_index: dict[str, set[str]] = {
            t["name"]: {c["name"] for c in t["columns"]} for t in tables
        }
        return {
            "path": str(path),
            "tables": tables,
            "table_names": [t["name"] for t in tables],
            "columns_by_table": {k: sorted(v) for k, v in col_index.items()},
        }
    finally:
        con.close()


def clear_schema_cache() -> None:
    introspect_schema.cache_clear()


def get_schema_summary(path: Path | None = None) -> str:
    """Compact schema string for prompts and /datadesk schema."""
    schema = introspect_schema(str(path) if path else None)
    lines: list[str] = [f"Warehouse: {schema['path']}", ""]
    for t in schema["tables"]:
        desc = f" — {t['description']}" if t.get("description") else ""
        lines.append(f"TABLE {t['name']}{desc}")
        for c in t["columns"]:
            null = " NULL" if c["nullable"] else ""
            lines.append(f"  - {c['name']}: {c['type']}{null}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def known_identifiers(path: Path | None = None) -> tuple[set[str], dict[str, set[str]]]:
    schema = introspect_schema(str(path) if path else None)
    tables = set(schema["table_names"])
    cols = {k: set(v) for k, v in schema["columns_by_table"].items()}
    return tables, cols
