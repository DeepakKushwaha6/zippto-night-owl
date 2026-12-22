"""M2 economics tests: order margin formula, reconciliation at order / city /
hour level, waterfall identities, store-cost totals."""
from __future__ import annotations

import pytest


def test_order_margin_formula_spotcheck(con):
    rows = con.execute(
        """SELECT f.order_margin, f.net_revenue, f.rider_cost, f.packaging,
                  f.gmv, f.discount, f.delivery_fee, f.hour_ist
           FROM fact_orders f LIMIT 500"""
    ).fetchall()
    rider = {r[0]: r[1] for r in
             con.execute("SELECT hour_ist, rider_cost_per_order FROM dim_rider_cost").fetchall()}
    for (m, nr, rc, pk, gmv, disc, fee, hr) in rows:
        assert nr == pytest.approx(0.22 * (gmv - disc) + fee, abs=1e-9)
        assert rc == pytest.approx(rider[hr], abs=1e-9)
        assert pk == pytest.approx(7.0, abs=1e-9)
        assert m == pytest.approx(nr - rc - pk, abs=1e-9)


def test_margin_reconciles_order_city_hour_week(con):
    total = con.execute("SELECT SUM(order_margin) FROM fact_orders").fetchone()[0]
    by_city = con.execute(
        "SELECT SUM(order_margin) FROM agg_city_nd").fetchone()[0]
    by_band = con.execute(
        "SELECT SUM(order_margin) FROM agg_band").fetchone()[0]
    by_week = con.execute(
        "SELECT SUM(order_margin) FROM agg_dashboard").fetchone()[0]
    assert total == pytest.approx(by_city, abs=1e-6)
    assert total == pytest.approx(by_band, abs=1e-6)
    assert total == pytest.approx(by_week, abs=1e-6)


def test_orders_reconcile_order_city_hour_week(con):
    total = con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0]
    for q in ["SELECT SUM(n_orders) FROM agg_city_nd",
              "SELECT SUM(n_orders) FROM agg_band",
              "SELECT SUM(n_orders) FROM agg_dashboard",
              "SELECT SUM(n_orders) FROM agg_nd"]:
        assert con.execute(q).fetchone()[0] == total


def test_night_margin_per_order_matches_answer(con):
    n_margin, n_orders = con.execute(
        """SELECT SUM(order_margin), COUNT(*) FROM fact_orders
           WHERE since_launch AND is_night""").fetchone()
    store_cost = con.execute(
        "SELECT cost_inr FROM night_store_cost_totals WHERE scope = 'ALL'").fetchone()[0]
    expected = (n_margin - store_cost) / n_orders
    got = con.execute(
        "SELECT margin_per_order FROM answer_q6 WHERE is_night").fetchone()[0]
    assert got == pytest.approx(expected, abs=1e-9)


def test_waterfall_identities(con):
    rows = con.execute(
        """SELECT bucket, gmv, discount, gmv_after_discount, commission, delivery_fees,
                  net_revenue, rider_cost, packaging, variable_margin, night_store_cost,
                  contribution_margin
           FROM waterfall WHERE scope = 'NIGHT_DAY'""").fetchall()
    assert len(rows) == 2
    for (b, gmv, disc, gmd, comm, fees, nr, rider, pk, vm, sc, cm) in rows:
        assert gmd == pytest.approx(gmv - disc, abs=1e-6)
        assert nr == pytest.approx(comm + fees, abs=1e-6)
        assert vm == pytest.approx(nr - rider - pk, abs=1e-6)
        assert cm == pytest.approx(vm - sc, abs=1e-6)


def test_store_cost_totals_consistent(con):
    all_cost = con.execute(
        "SELECT cost_inr FROM night_store_cost_totals WHERE scope = 'ALL'").fetchone()[0]
    city_sum = con.execute(
        "SELECT SUM(cost_inr) FROM night_store_cost_totals WHERE scope = 'CITY'"
    ).fetchone()[0]
    week_sum = con.execute(
        "SELECT SUM(cost_inr) FROM night_store_cost_totals WHERE scope = 'WEEK'"
    ).fetchone()[0]
    assert all_cost == pytest.approx(city_sum, abs=1e-9)
    assert all_cost == pytest.approx(week_sum, abs=1e-9)


def test_night_and_day_are_exhaustive(con):
    n = con.execute(
        """SELECT COUNT(*) FROM fact_orders f
           WHERE (f.is_night AND hour_ist >= 4) OR (NOT f.is_night AND hour_ist < 4)"""
    ).fetchone()[0]
    assert n == 0
    bands = {r[0] for r in con.execute("SELECT DISTINCT hour_band FROM fact_orders").fetchall()}
    assert bands == {"00-04", "04-08", "08-12", "12-16", "16-20", "20-24"}
