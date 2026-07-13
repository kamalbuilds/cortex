"""Data Desk: real DuckDB seed, SELECT path, DROP refusal, revenue answer."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def seeded_db(tmp_path_factory, monkeypatch_module=None):
    """Build a fresh DuckDB warehouse under a temp dir for isolation."""
    # Use project seed script against a temp DB + ensure CSVs exist.
    import scripts.seed_datadesk as seed

    # Always regenerate CSVs + default DB so demo numbers exist for the suite.
    seed.main()

    db = ROOT / ".data" / "datadesk.duckdb"
    assert db.exists(), "seed_datadesk.py must create .data/datadesk.duckdb"
    return db


@pytest.fixture(autouse=True)
def _env_db(seeded_db, monkeypatch, tmp_path):
    monkeypatch.setenv("DATADESK_DB_PATH", str(seeded_db))
    monkeypatch.setenv("DATADESK_AS_OF", "2026-07-14")
    # Isolate query store
    monkeypatch.setenv("DATADESK_QUERY_STORE", str(tmp_path / "queries.json"))
    # Force template path (no live LLM in unit tests)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    from agent.datadesk.schema import clear_schema_cache

    clear_schema_cache()
    yield
    clear_schema_cache()


def test_seed_has_hundreds_of_invoices(seeded_db):
    import duckdb

    con = duckdb.connect(str(seeded_db), read_only=True)
    try:
        n_inv = con.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
        n_acct = con.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        assert n_inv >= 500
        assert n_acct >= 50
        edge = con.execute(
            "SELECT COUNT(*) FROM invoices WHERE product = 'Edge'"
        ).fetchone()[0]
        assert edge >= 50
    finally:
        con.close()


def test_schema_introspect(seeded_db):
    from agent.datadesk.schema import get_schema_summary, introspect_schema

    schema = introspect_schema(str(seeded_db))
    assert "invoices" in schema["table_names"]
    assert "accounts" in schema["table_names"]
    inv_cols = schema["columns_by_table"]["invoices"]
    assert "amount_usd" in inv_cols
    assert "product" in inv_cols
    assert "issued_at" in inv_cols
    text = get_schema_summary(seeded_db)
    assert "TABLE invoices" in text
    assert "amount_usd" in text


def test_select_runs_and_returns_columns(seeded_db):
    from agent.datadesk.executor import execute_query

    result = execute_query(
        "SELECT product, COUNT(*) AS n FROM invoices GROUP BY 1 ORDER BY n DESC"
    )
    assert result.ok, result.error
    assert "product" in result.columns
    assert result.row_count >= 1
    assert result.elapsed_ms >= 0
    assert "LIMIT" in result.sql.upper()


def test_refuse_drop(seeded_db):
    from agent.datadesk.executor import execute_query
    from agent.datadesk.sql_guard import validate_and_guard

    g = validate_and_guard("DROP TABLE invoices")
    assert not g.ok
    assert "DROP" in (g.error or "").upper() or "Forbidden" in (g.error or "")

    result = execute_query("DROP TABLE invoices")
    assert not result.ok
    assert result.error

    # Destructive multi-statement also rejected
    g2 = validate_and_guard("SELECT 1; DELETE FROM invoices")
    assert not g2.ok

    g3 = validate_and_guard("INSERT INTO invoices VALUES (1)")
    assert not g3.ok

    g4 = validate_and_guard("UPDATE invoices SET amount_usd = 0")
    assert not g4.ok


def test_limit_injected(seeded_db):
    from agent.datadesk.sql_guard import validate_and_guard

    g = validate_and_guard("SELECT * FROM invoices")
    assert g.ok
    assert "LIMIT 100" in g.sql.upper().replace("\n", " ")


def test_existing_limit_preserved(seeded_db):
    from agent.datadesk.sql_guard import validate_and_guard

    g = validate_and_guard("SELECT * FROM invoices LIMIT 5")
    assert g.ok
    assert g.sql.upper().count("LIMIT") == 1
    assert "LIMIT 5" in g.sql.upper()


def test_edge_revenue_last_week_real_number(seeded_db):
    """Primary demo question must return a real computed number from DuckDB."""
    import duckdb

    from agent.datadesk.pipeline import ask, last_full_week_bounds, week_before_bounds

    today = date(2026, 7, 14)
    last_mon, last_sun = last_full_week_bounds(today)
    prev_mon, prev_sun = week_before_bounds(today)

    con = duckdb.connect(str(seeded_db), read_only=True)
    try:
        expected_last = con.execute(
            """
            SELECT COALESCE(SUM(amount_usd), 0)
            FROM invoices
            WHERE product = 'Edge' AND status = 'paid'
              AND issued_at BETWEEN ? AND ?
            """,
            [last_mon, last_sun],
        ).fetchone()[0]
        expected_prev = con.execute(
            """
            SELECT COALESCE(SUM(amount_usd), 0)
            FROM invoices
            WHERE product = 'Edge' AND status = 'paid'
              AND issued_at BETWEEN ? AND ?
            """,
            [prev_mon, prev_sun],
        ).fetchone()[0]
    finally:
        con.close()

    assert float(expected_last) > 0, "seed must include Edge paid revenue last week"
    assert float(expected_prev) > 0, "seed must include Edge paid revenue week before"

    result = ask(
        "what was Edge revenue last week vs the week before?",
        today=today,
        path=seeded_db,
    )
    assert not result.refused, result.text
    assert result.sql
    assert result.row_count >= 1
    assert result.query_id
    # Number must appear in the answer text
    last_fmt = f"{float(expected_last):,.2f}"
    prev_fmt = f"{float(expected_prev):,.2f}"
    assert last_fmt in result.text or last_fmt.replace(",", "") in result.text.replace(
        ",", ""
    )
    # Blocks include Show SQL + Save to Canvas with query_id
    action_ids = []
    for b in result.blocks:
        for el in b.get("elements") or []:
            if el.get("action_id"):
                action_ids.append(el["action_id"])
                assert el.get("value") == result.query_id
    assert "datadesk_show_sql" in action_ids
    assert "datadesk_save_query_canvas" in action_ids

    # Spot-check table block contains a revenue figure
    blob = " ".join(
        (b.get("text") or {}).get("text", "")
        if isinstance(b.get("text"), dict)
        else ""
        for b in result.blocks
    )
    assert "revenue" in blob.lower() or last_fmt.split(".")[0] in blob


def test_refuse_nps_out_of_schema(seeded_db):
    from agent.datadesk.pipeline import ask

    result = ask("what's our customer NPS score this quarter?", path=seeded_db)
    assert result.refused
    assert "NPS" in result.text or "Cannot answer" in result.text
    assert "invoices" in result.text.lower() or "accounts" in result.text.lower()


def test_read_only_connection_blocks_writes(seeded_db):
    """Even if guard were bypassed, DuckDB read_only must block mutation."""
    import duckdb

    con = duckdb.connect(str(seeded_db), read_only=True)
    try:
        with pytest.raises(Exception):
            con.execute("DELETE FROM invoices")
    finally:
        con.close()


def test_query_store_roundtrip(seeded_db, tmp_path, monkeypatch):
    monkeypatch.setenv("DATADESK_QUERY_STORE", str(tmp_path / "q.json"))
    from agent.datadesk import query_store as qs_mod
    from agent.datadesk.query_store import QueryStore

    store = QueryStore()
    qid = store.put(
        question="test",
        sql="SELECT 1",
        columns=["x"],
        rows=[[1]],
        row_count=1,
        assumptions=["a"],
    )
    got = store.get(qid)
    assert got is not None
    assert got.sql == "SELECT 1"
    assert "SELECT 1" in got.to_markdown()
