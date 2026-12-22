"""M1 cleaning tests: row-count reconciliation at every step, uniqueness,
no test rows, four cities only, store-night calendar, all DQ checks."""
from __future__ import annotations

import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent


def _n_lines(p: pathlib.Path) -> int:
    import gzip
    opener = gzip.open if str(p).endswith(".gz") else open
    with opener(p, "rb") as f:
        return sum(1 for _ in f) - 1  # minus header


def test_raw_row_count_matches_source_files():
    parts = sum(_n_lines(REPO / f"data/orders_part{i}.csv.gz") for i in (1, 2, 3))
    import duckdb

    con = duckdb.connect(str(REPO / "outputs" / "zippto.duckdb"), read_only=True)
    db_n = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
    con.close()
    assert db_n == parts


def test_row_count_reconciliation_every_step(con):
    steps = con.execute(
        "SELECT step_no, rows_before, rows_after, rows_delta FROM dq_steps ORDER BY step_no"
    ).fetchall()
    # each step's before equals previous step's after (except step 0)
    for i in range(1, len(steps)):
        assert steps[i][1] == steps[i - 1][2], f"step {steps[i][0]} before != previous after"
        assert steps[i][3] == steps[i][2] - steps[i][1], f"step {steps[i][0]} delta inconsistent"
    # final delivered count equals orders_clean
    final = steps[-1][2]
    n_clean = con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0]
    assert final == n_clean


def test_unique_order_id(con):
    n, nd = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT order_id) FROM orders_clean"
    ).fetchone()
    assert n == nd


def test_no_test_rows(con):
    n = con.execute(
        "SELECT COUNT(*) FROM orders_clean WHERE is_test = 1 "
        "OR order_id LIKE 'T%' OR customer_id = 'C_TEST_QA'"
    ).fetchone()[0]
    assert n == 0


def test_only_four_canonical_cities(con):
    cities = {r[0] for r in con.execute("SELECT DISTINCT city FROM orders_clean").fetchall()}
    assert cities == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}


def test_all_dq_checks_pass(con):
    bad = con.execute("SELECT * FROM dq_checks WHERE value <> expected").fetchall()
    assert bad == [], f"failing checks: {bad}"


def test_store_night_calendar(con):
    stores = con.execute(
        "SELECT COUNT(*) FROM dim_stores WHERE night_enabled"
    ).fetchone()[0]
    nights = con.execute("SELECT COUNT(*) FROM dim_nights").fetchone()[0]
    rows = con.execute("SELECT COUNT(*) FROM dim_store_nights").fetchone()[0]
    assert rows == stores * nights
    # nights = every date from launch to the last delivered order date (refund timestamps do not count)
    max_date = con.execute(
        """SELECT MAX(CAST(created_at_ist AS DATE))
           FROM orders_clean"""
    ).fetchone()[0]
    expected_nights = (max_date - con.execute(
        "SELECT MIN(night_date) FROM dim_nights").fetchone()[0]).days + 1
    assert nights == expected_nights
    # cost = 2300 x store-nights
    total = con.execute("SELECT SUM(cost_inr) FROM dim_store_nights").fetchone()[0]
    assert total == 2300.0 * rows


def test_refunds_linked_no_orphans(con):
    orphans = con.execute(
        """SELECT COUNT(*) FROM stg_s4 r WHERE r.is_refund = 1
           AND r.base_order_id NOT IN (SELECT order_id FROM orders_clean)"""
    ).fetchone()[0]
    assert orphans == 0
    # every refund row got the base order's city and night flag
    bad = con.execute(
        """SELECT COUNT(*) FROM refunds_clean r
           JOIN orders_clean b USING (order_id)
           WHERE r.city <> b.city"""
    ).fetchone()[0]
    assert bad == 0


def test_no_cancelled_no_null_delivered_minutes(con):
    assert con.execute(
        "SELECT COUNT(*) FROM orders_clean WHERE status <> 'DELIVERED'").fetchone()[0] == 0
    assert con.execute(
        "SELECT COUNT(*) FROM orders_clean WHERE delivered_minutes IS NULL").fetchone()[0] == 0
