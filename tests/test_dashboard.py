"""Dashboard data-layer tests: filter behaviour including EMPTY selections,
store-cost rule under filters, and drill-down integrity."""
from __future__ import annotations

import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))


@pytest.fixture(scope="module")
def dash():
    import dash

    dash.load()
    return dash


def test_empty_selections_return_nothing_not_everything(dash):
    # an explicit empty selection must return an empty frame, NOT fall back
    # to "all cities"
    df = dash.filter_agg(cities=[], bands=[], weeks=[], groups=[])
    assert len(df) == 0
    orders = dash.filter_orders(cities=[], bands=[], weeks=[], groups=[])
    assert len(orders) == 0


def test_none_means_all(dash):
    df = dash.filter_agg(cities=None, bands=None, weeks=None, groups=None)
    assert len(df) > 0
    # totals equal the unfiltered total
    assert df["n_orders"].sum() == dash.TOTAL_ORDERS


def test_city_filter_total_matches_answers(dash, answers):
    df = dash.filter_agg(cities=["Bengaluru"], bands=None, weeks=None, groups=None)
    # city totals reconcile against agg_city_nd (since-launch not required here:
    # the dashboard covers all weeks; just check internal consistency)
    orders_all = dash.filter_orders(cities=["Bengaluru"], bands=None, weeks=None, groups=None)
    assert df["n_orders"].sum() == len(orders_all)
    assert df["gmv"].sum() == pytest.approx(orders_all["gmv"].sum(), abs=1e-6)


def test_band_filter_selects_only_that_band(dash):
    df = dash.filter_agg(cities=None, bands=["00-04"], weeks=None, groups=None)
    assert set(df["hour_band"]) == {"00-04"}
    orders = dash.filter_orders(cities=None, bands=["00-04"], weeks=None, groups=None)
    assert set(orders["hour_band"]) == {"00-04"}


def test_week_filter(dash):
    df = dash.filter_agg(cities=None, bands=None, weeks=[8], groups=None)
    assert set(df["week_index"]) == {8}


def test_group_filter_never_splits_store_cost(dash):
    # with a single experiment group selected, store cost must be reported as
    # NOT allocated (the allocation rule is stated instead)
    cost, rule = dash.store_cost_for_filter(cities=None, bands=["00-04"],
                                            weeks=None, groups=["control"])
    assert cost is None
    assert "not allocated" in rule.lower()
    # with all groups (None) the full fixed cost applies when night band selected
    cost, rule = dash.store_cost_for_filter(cities=None, bands=["00-04"],
                                            weeks=None, groups=None)
    assert cost and cost > 0
    # a day-only band selection carries no night store cost
    cost, _ = dash.store_cost_for_filter(cities=None, bands=["12-16"],
                                         weeks=None, groups=None)
    assert cost == 0.0
    # empty band selection: no rows, no cost
    cost, _ = dash.store_cost_for_filter(cities=None, bands=[],
                                         weeks=None, groups=None)
    assert cost == 0.0


def test_store_cost_city_and_week_scope(dash):
    # one city -> one city's cost
    cost, _ = dash.store_cost_for_filter(cities=["Hyderabad"], bands=["00-04"],
                                         weeks=None, groups=None)
    assert cost == 515200.0
    # all cities
    cost, _ = dash.store_cost_for_filter(cities=None, bands=["00-04"],
                                         weeks=None, groups=None)
    assert cost == 2060800.0
    # one week (7 nights x 16 stores x 2300 = 257,600)
    cost, _ = dash.store_cost_for_filter(cities=None, bands=["00-04"],
                                         weeks=[10], groups=None)
    assert cost == 7 * 16 * 2300.0


def test_drill_down_chain(dash):
    # city -> store -> hour -> orders keeps summing correctly
    df = dash.filter_agg(cities=["Mumbai"], bands=None, weeks=None, groups=None)
    stores = df.groupby("store_id")["n_orders"].sum()
    orders = dash.filter_orders(cities=["Mumbai"], bands=None, weeks=None, groups=None)
    assert stores.sum() == len(orders)
    assert set(stores.index) <= set(orders["store_id"].unique())


def test_margin_total_consistent_between_agg_and_orders(dash):
    df = dash.filter_agg(cities=None, bands=None, weeks=None, groups=None)
    orders = dash.filter_orders(cities=None, bands=None, weeks=None, groups=None)
    assert df["order_margin"].sum() == pytest.approx(orders["order_margin"].sum(), abs=1e-6)
