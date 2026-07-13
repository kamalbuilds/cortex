#!/usr/bin/env python3
"""Generate Data Desk seed CSVs and build DuckDB warehouse.

Produces:
  data/datadesk/accounts.csv
  data/datadesk/invoices.csv
  .data/datadesk.duckdb

Rows are deterministic (fixed seed) so demo numbers stay stable across rebuilds.
"""

from __future__ import annotations

import csv
import hashlib
import random
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_DIR = ROOT / "data" / "datadesk"
DB_PATH = ROOT / ".data" / "datadesk.duckdb"

# Anchor "today" so last-week / week-before windows are stable for demos.
# Override with DATADESK_AS_OF=YYYY-MM-DD if needed.
import os

_AS_OF_ENV = os.environ.get("DATADESK_AS_OF")
AS_OF = date.fromisoformat(_AS_OF_ENV) if _AS_OF_ENV else date(2026, 7, 14)

PRODUCTS = [
    ("Edge", 0.42),
    ("Core", 0.28),
    ("Atlas", 0.15),
    ("Pulse", 0.10),
    ("Beacon", 0.05),
]

STATUSES = [
    ("paid", 0.78),
    ("open", 0.12),
    ("past_due", 0.06),
    ("void", 0.04),
]

PLANS = ["starter", "growth", "enterprise", "pilot"]
REGIONS = ["us-east", "us-west", "eu-west", "ap-south", "latam"]


def _weighted_choice(rng: random.Random, items: list[tuple[str, float]]) -> str:
    labels, weights = zip(*items)
    return rng.choices(list(labels), weights=list(weights), k=1)[0]


def _account_id(i: int) -> str:
    return f"acct_{i:04d}"


def _invoice_id(i: int) -> str:
    return f"inv_{i:05d}"


def generate_accounts(rng: random.Random, n: int = 80) -> list[dict]:
    accounts: list[dict] = []
    for i in range(1, n + 1):
        created = AS_OF - timedelta(days=rng.randint(30, 400))
        accounts.append(
            {
                "account_id": _account_id(i),
                "account_name": f"Customer {i:03d}",
                "plan": rng.choice(PLANS),
                "region": rng.choice(REGIONS),
                "industry": rng.choice(
                    ["fintech", "saas", "health", "retail", "logistics", "media"]
                ),
                "created_at": created.isoformat(),
                "is_active": "true" if rng.random() > 0.08 else "false",
            }
        )
    return accounts


def generate_invoices(
    rng: random.Random,
    accounts: list[dict],
    *,
    weeks_back: int = 10,
    target_rows: int = 650,
) -> list[dict]:
    """Hundreds of invoices spanning ~weeks_back weeks with Edge-heavy revenue."""
    invoices: list[dict] = []
    start = AS_OF - timedelta(weeks=weeks_back)
    day_span = (AS_OF - start).days
    inv_n = 0

    # Base amount ranges by product (USD).
    amount_ranges = {
        "Edge": (800, 12000),
        "Core": (400, 6000),
        "Atlas": (1200, 18000),
        "Pulse": (200, 3500),
        "Beacon": (150, 2000),
    }

    account_ids = [a["account_id"] for a in accounts]
    while inv_n < target_rows:
        inv_n += 1
        product = _weighted_choice(rng, PRODUCTS)
        lo, hi = amount_ranges[product]
        amount = round(rng.uniform(lo, hi), 2)
        status = _weighted_choice(rng, STATUSES)
        issued = start + timedelta(days=rng.randint(0, max(day_span - 1, 0)))
        # Due ~14-45 days after issue
        due = issued + timedelta(days=rng.randint(14, 45))
        paid_at = ""
        if status == "paid":
            paid_at = (issued + timedelta(days=rng.randint(1, 40))).isoformat()
        invoices.append(
            {
                "invoice_id": _invoice_id(inv_n),
                "account_id": rng.choice(account_ids),
                "product": product,
                "amount_usd": f"{amount:.2f}",
                "currency": "USD",
                "status": status,
                "issued_at": issued.isoformat(),
                "due_at": due.isoformat(),
                "paid_at": paid_at,
                "line_items": rng.randint(1, 5),
            }
        )

    # Guarantee Edge has substantial paid volume in last two full calendar weeks
    # so demo "Edge revenue last week vs week before" always has real numbers.
    last_monday = AS_OF - timedelta(days=AS_OF.weekday() + 7)
    week_before_monday = last_monday - timedelta(days=7)
    for week_start, boost_n, base in (
        (last_monday, 28, 4200),
        (week_before_monday, 24, 3800),
    ):
        for j in range(boost_n):
            inv_n += 1
            day = week_start + timedelta(days=rng.randint(0, 6))
            if day >= AS_OF:
                day = week_start + timedelta(days=j % 5)
            amount = round(base + rng.uniform(-800, 2400) + j * 37.5, 2)
            invoices.append(
                {
                    "invoice_id": _invoice_id(inv_n),
                    "account_id": rng.choice(account_ids),
                    "product": "Edge",
                    "amount_usd": f"{amount:.2f}",
                    "currency": "USD",
                    "status": "paid",
                    "issued_at": day.isoformat(),
                    "due_at": (day + timedelta(days=30)).isoformat(),
                    "paid_at": (day + timedelta(days=rng.randint(1, 10))).isoformat(),
                    "line_items": rng.randint(1, 3),
                }
            )

    invoices.sort(key=lambda r: (r["issued_at"], r["invoice_id"]))
    return invoices


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise SystemExit(f"no rows for {path}")
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def build_duckdb(accounts_csv: Path, invoices_csv: Path, db_path: Path) -> None:
    import duckdb

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            f"""
            CREATE TABLE accounts AS
            SELECT
              account_id::VARCHAR AS account_id,
              account_name::VARCHAR AS account_name,
              plan::VARCHAR AS plan,
              region::VARCHAR AS region,
              industry::VARCHAR AS industry,
              CAST(created_at AS DATE) AS created_at,
              CAST(is_active AS BOOLEAN) AS is_active
            FROM read_csv_auto('{accounts_csv.as_posix()}', header=true)
            """
        )
        con.execute(
            f"""
            CREATE TABLE invoices AS
            SELECT
              invoice_id::VARCHAR AS invoice_id,
              account_id::VARCHAR AS account_id,
              product::VARCHAR AS product,
              CAST(amount_usd AS DOUBLE) AS amount_usd,
              currency::VARCHAR AS currency,
              status::VARCHAR AS status,
              CAST(issued_at AS DATE) AS issued_at,
              CAST(due_at AS DATE) AS due_at,
              TRY_CAST(NULLIF(TRIM(CAST(paid_at AS VARCHAR)), '') AS DATE) AS paid_at,
              CAST(line_items AS INTEGER) AS line_items
            FROM read_csv_auto(
              '{invoices_csv.as_posix()}',
              header=true,
              all_varchar=true
            )
            """
        )
        # Lightweight catalog comments via a meta table for schema introspector.
        con.execute(
            """
            CREATE TABLE _datadesk_meta AS
            SELECT * FROM (VALUES
              ('accounts', 'SaaS customer accounts with plan and region'),
              ('invoices', 'Billing invoices by product (Edge, Core, Atlas, Pulse, Beacon)')
            ) AS t(table_name, description)
            """
        )
        n_acct = con.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        n_inv = con.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
        edge_paid = con.execute(
            """
            SELECT COALESCE(SUM(amount_usd), 0)
            FROM invoices
            WHERE product = 'Edge' AND status = 'paid'
            """
        ).fetchone()[0]
        print(f"DuckDB written: {db_path}")
        print(f"  accounts={n_acct} invoices={n_inv} edge_paid_usd={edge_paid:,.2f}")
    finally:
        con.close()


def fingerprint(rows: list[dict]) -> str:
    h = hashlib.sha256()
    for r in rows:
        h.update(repr(sorted(r.items())).encode())
    return h.hexdigest()[:12]


def main() -> None:
    rng = random.Random(42)
    accounts = generate_accounts(rng, n=80)
    invoices = generate_invoices(rng, accounts, weeks_back=10, target_rows=650)

    accounts_csv = CSV_DIR / "accounts.csv"
    invoices_csv = CSV_DIR / "invoices.csv"
    write_csv(accounts_csv, accounts)
    write_csv(invoices_csv, invoices)

    print(f"Wrote {accounts_csv} ({len(accounts)} rows)")
    print(f"Wrote {invoices_csv} ({len(invoices)} rows) fp={fingerprint(invoices)}")
    print(f"AS_OF={AS_OF.isoformat()}")

    build_duckdb(accounts_csv, invoices_csv, DB_PATH)


if __name__ == "__main__":
    main()
