"""dash.py - data layer for the Streamlit dashboard.

Loads the small pre-aggregated parquet files produced by sql/08 and exposes
pure, testable filter functions.  Filter semantics:
    None  -> no filter (all values)
    []    -> explicitly empty selection -> empty result (never falls back to all)
    [...] -> only those values

Night store cost under filters (rule used everywhere in the app):
    * it is a FIXED cost of the city x date calendar (2,300/store-night),
    * shown only when the night band 00-04 is in scope,
    * scoped to the selected cities and weeks,
    * NOT split across experiment groups: if a specific group is selected the
      cost is reported separately as 'not allocated' (the same fixed cost is
      incurred whichever group we look at).
"""
from __future__ import annotations

import pathlib

import pandas as pd

REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "outputs"

ALL_GROUPS = ["control", "free_delivery"]
NIGHT_BAND = "00-04"

_agg: pd.DataFrame | None = None
_orders: pd.DataFrame | None = None
_cost: pd.DataFrame | None = None
TOTAL_ORDERS = 0


def load() -> None:
    global _agg, _orders, _cost, TOTAL_ORDERS
    _agg = pd.read_parquet(OUT / "agg_dashboard.parquet")
    _orders = pd.read_parquet(OUT / "fact_orders_min.parquet")
    _cost = pd.read_parquet(OUT / "night_store_cost.parquet")
    TOTAL_ORDERS = int(_agg["n_orders"].sum())


def _sel(values, col_series):
    """None -> all; list -> isin (empty list selects nothing)."""
    if values is None:
        return pd.Series(True, index=col_series.index)
    return col_series.isin(list(values))


def filter_agg(cities=None, bands=None, weeks=None, groups=None) -> pd.DataFrame:
    assert _agg is not None, "call dash.load() first"
    m = (_sel(cities, _agg["city"])
         & _sel(bands, _agg["hour_band"])
         & _sel(weeks, _agg["week_index"])
         & _sel(groups, _agg["experiment_group"]))
    return _agg[m].copy()


def filter_orders(cities=None, bands=None, weeks=None, groups=None) -> pd.DataFrame:
    assert _orders is not None, "call dash.load() first"
    m = (_sel(cities, _orders["city"])
         & _sel(bands, _orders["hour_band"])
         & _sel(weeks, _orders["week_index"])
         & _sel(groups, _orders["experiment_group"]))
    return _orders[m].copy()


def store_cost_for_filter(cities=None, bands=None, weeks=None, groups=None):
    """Return (cost_inr_or_None, rule_explanation) for the current filter."""
    assert _cost is not None, "call dash.load() first"
    if bands is not None and NIGHT_BAND not in bands:
        return 0.0, ("night store cost only exists for the 00-04 band; this "
                     "selection contains no night hours, so cost = 0")
    if bands is not None and len(bands) == 0:
        return 0.0, "empty selection: no rows, no cost"
    if groups is not None and set(groups) != set(ALL_GROUPS):
        return None, ("night store cost is a FIXED city-level cost and is NOT "
                      "allocated to a single experiment group. Both groups "
                      "incur the same store-nights; margins below are shown "
                      "BEFORE store cost. Switch the group filter to 'All' to "
                      "see the fixed cost line.")
    m = pd.Series(True, index=_cost.index)
    if cities is not None:
        m &= _sel(cities, _cost["city"])
    if weeks is not None:
        m &= _sel(weeks, _cost["week_index"])
    total = float(_cost[m]["cost_inr"].sum())
    rule = ("fixed cost = 2,300 INR x night-enabled stores x nights, from the "
            "store x date calendar (includes store-nights with zero orders); "
            "scoped to the selected cities and weeks")
    return total, rule


def metrics(cities=None, bands=None, weeks=None, groups=None) -> dict:
    """Headline KPIs for the current filter, all derived from the same frames."""
    agg = filter_agg(cities, bands, weeks, groups)
    orders = filter_orders(cities, bands, weeks, groups)
    cost, cost_rule = store_cost_for_filter(cities, bands, weeks, groups)
    n = int(agg["n_orders"].sum())
    if n == 0:
        return {"orders": 0, "empty": True, "store_cost": cost, "store_cost_rule": cost_rule}
    gmv = float(agg["gmv"].sum())
    margin = float(agg["order_margin"].sum())
    on_time = float(agg["n_on_time"].sum())
    # repeat rate needs customer-level data: share of customers in scope with >=2 orders
    cust_counts = orders.groupby("customer_id").size()
    repeat_rate = float((cust_counts >= 2).mean()) * 100.0
    margin_incl = None
    if cost:
        margin_incl = (margin - cost) / n
    return {
        "orders": n,
        "gmv": gmv,
        "aov": gmv / n,
        "margin_per_order": margin / n,
        "margin_per_order_incl_store_cost": margin_incl,
        "store_cost": cost,
        "store_cost_rule": cost_rule,
        "on_time_pct": 100.0 * on_time / n,
        "repeat_rate_pct": repeat_rate,
        "refund_gmv": float(agg["refund_gmv"].sum()),
        "empty": False,
    }
