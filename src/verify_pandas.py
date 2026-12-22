"""verify_pandas.py - recompute all 12 answers in pandas, independently.

Deliberately does NOT reuse the DuckDB SQL or its outputs: it reads the raw
CSVs, applies the cleaning rules from scratch with pandas operations and
compares every answer with outputs/answers.json.  Any mismatch fails the run.
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd

REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "outputs"
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurgaon": "Gurugram", "gurugram": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}


def load_raw() -> pd.DataFrame:
    parts = [pd.read_csv(REPO / f"data/orders_part{i}.csv.gz") for i in (1, 2, 3)]
    df = pd.concat(parts, ignore_index=True)
    # timestamps: legacy_pos rows end in Z (UTC) -> IST (+5:30); app rows already IST
    is_utc = df["created_at"].str.endswith("Z")
    ts = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    ts.loc[~is_utc] = pd.to_datetime(df.loc[~is_utc, "created_at"], errors="coerce")
    ts.loc[is_utc] = (
        pd.to_datetime(df.loc[is_utc, "created_at"], utc=True, errors="coerce")
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    df["created_at_ist"] = ts
    df["city"] = df["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
    return df


def run() -> bool:
    raw = load_raw()
    n_raw = len(raw)

    # ---- cleaning (same rules as sql/02, written independently) ----
    # byte-identical duplicates are counted on the RAW strings, before any
    # normalisation (this is the "1,133 exact copies" trap); the pipeline
    # itself normalises first and then dedups on order_id, so we also keep
    # the total removed and derive the repeated-order_id split from it.
    raw_str = pd.concat(
        [pd.read_csv(REPO / f"data/orders_part{i}.csv.gz", dtype=str) for i in (1, 2, 3)],
        ignore_index=True,
    )
    n_exact_removed = len(raw_str) - len(raw_str.drop_duplicates())
    exact_dedup = raw.drop_duplicates()
    id_dedup = exact_dedup.drop_duplicates(subset="order_id", keep="first")
    n_total_dups = n_raw - len(id_dedup)
    n_id_removed = n_total_dups - n_exact_removed

    is_test = (
        id_dedup["is_test"].astype(bool)
        | id_dedup["order_id"].str.startswith("T")
        | (id_dedup["customer_id"] == "C_TEST_QA")
    )
    non_test = id_dedup[~is_test]
    delivered = non_test[non_test["status"] == "DELIVERED"].copy()
    refunds = non_test[non_test["status"] == "REFUNDED"].copy()
    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)

    # ---- dimensions ----
    stores = pd.read_csv(REPO / "data/stores.csv")
    rider_cost = pd.read_csv(REPO / "data/cost_rider_by_hour.csv").set_index("hour")[
        "rider_cost_per_order"
    ]
    assign = pd.read_csv(REPO / "data/experiment_assignment.csv.gz")

    # ---- economics on delivered orders ----
    delivered["hour"] = delivered["created_at_ist"].dt.hour
    delivered["is_night"] = delivered["hour"] < 4
    delivered["since_launch"] = delivered["created_at_ist"] >= LAUNCH
    delivered["net_revenue"] = (
        0.22 * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    )
    delivered["rider_cost"] = delivered["hour"].map(rider_cost)
    delivered["margin"] = delivered["net_revenue"] - delivered["rider_cost"] - 7.0
    delivered["on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]

    # night store calendar: night-enabled stores x every night from launch to
    # the last timestamp in the RAW data (never derived from orders)
    n_nights = int((raw.loc[raw["status"] == "DELIVERED", "created_at_ist"].max().date() - LAUNCH.date()).days) + 1
    night_enabled = stores[stores["night_enabled"].astype(str) == "True"]
    n_stores = len(night_enabled)
    store_cost_total = 2300.0 * n_stores * n_nights
    city_store_cost = night_enabled.groupby("city").size() * 2300.0 * n_nights

    since = delivered[delivered["since_launch"]]
    night = since[since["is_night"]]
    day = since[~since["is_night"]]

    # refunds linked to their base order's attributes.
    # merge suffixes: refund keeps its own columns (gmv, city, ...); the base
    # order's overlapping columns become *_base; is_night / since_launch are
    # unique to the base frame and come through unsuffixed.
    base_cols = delivered.set_index("order_id")[
        ["city", "created_at_ist", "is_night", "since_launch", "gmv"]
    ]
    rb = refunds.merge(base_cols, left_on="base_order_id", right_index=True,
                       how="left", suffixes=("", "_base"))
    rb_since = rb[rb["since_launch"].fillna(False)].copy()
    rb_since["base_city"] = rb_since["city_base"]
    rb_since["base_night"] = rb_since["is_night"].astype(bool)

    # ---- the 12 answers ----
    ans: dict = {}
    ans["Q1"] = {"delivered_orders": int(len(delivered))}

    net = (since.groupby("city")["gmv"].sum()
           .add(rb_since.groupby("base_city")["gmv"].sum(), fill_value=0.0))
    ranking = net.sort_values(ascending=False)
    ans["Q2"] = {"ranking": [{"city": k, "net_gmv": round(float(v), 2)}
                             for k, v in ranking.items()]}

    ans["Q3"] = {
        "night_share_pct": round(100.0 * len(night) / len(since), 4),
        "night_orders": int(len(night)),
        "total_orders": int(len(since)),
    }
    ans["Q4"] = {
        "night_aov": round(float(night["gmv"].mean()), 2),
        "day_aov": round(float(day["gmv"].mean()), 2),
        "night_orders": int(len(night)),
        "day_orders": int(len(day)),
    }
    ans["Q5"] = {
        "night_on_time_pct": round(100.0 * float(night["on_time"].mean()), 2),
        "day_on_time_pct": round(100.0 * float(day["on_time"].mean()), 2),
    }
    night_contrib = float(night["margin"].sum()) - store_cost_total
    day_contrib = float(day["margin"].sum())
    ans["Q6"] = {
        "night_margin_per_order": round(night_contrib / len(night), 2),
        "day_margin_per_order": round(day_contrib / len(day), 2),
        "night_store_cost": round(store_cost_total, 2),
        "night_orders": int(len(night)),
        "day_orders": int(len(day)),
    }
    city_night = night.groupby("city")["margin"].agg(["sum", "count"])
    city_cm = (city_night["sum"] - city_store_cost) / city_night["count"]
    worst = city_cm.idxmin()
    ans["Q7"] = {
        "worst_city": worst,
        "worst_margin_per_night_order": round(float(city_cm.min()), 2),
        "by_city": [{"city": k, "margin_per_night_order": round(float(v), 2)}
                    for k, v in city_cm.sort_values().items()],
    }

    nc = night.groupby("customer_id").size()
    ans["Q8"] = {
        "night_repeat_rate_pct": round(100.0 * float((nc >= 2).mean()), 2),
        "customers": int(len(nc)),
        "repeat_customers": int((nc >= 2).sum()),
    }

    night_refund = float(-rb_since.loc[rb_since["base_night"], "gmv"].sum())
    day_refund = float(-rb_since.loc[~rb_since["base_night"], "gmv"].sum())
    ans["Q9"] = {
        "night_refund_rate_pct": round(100.0 * night_refund / float(night["gmv"].sum()), 3),
        "day_refund_rate_pct": round(100.0 * day_refund / float(day["gmv"].sum()), 3),
    }

    ans["Q10"] = {
        "duplicate_rows_removed": int(n_exact_removed + n_id_removed),
        "exact_duplicate_rows": int(n_exact_removed),
        "repeated_order_id_rows": int(n_id_removed),
        "refund_dup_rows_removed": int(
            (raw["status"] == "REFUNDED").sum()
            - raw.loc[raw["status"] == "REFUNDED", "order_id"].nunique()
        ),
    }
    ans["Q11"] = {"utc_stamped_raw_rows": int((raw["source_system"] == "legacy_pos").sum())}

    night_orders = since[since["is_night"]].groupby("customer_id").size()
    g = assign.groupby("experiment_group")["customer_id"].count()
    night_by_g = (
        assign.assign(n=assign["customer_id"].map(night_orders).fillna(0))
        .groupby("experiment_group")["n"].agg(["sum", "count"])
    )
    per_user = night_by_g["sum"] / night_by_g["count"]
    lift = 100.0 * (per_user["free_delivery"] - per_user["control"]) / per_user["control"]
    ans["Q12"] = {
        "free_delivery_per_user": round(float(per_user["free_delivery"]), 4),
        "control_per_user": round(float(per_user["control"]), 4),
        "lift_pct": round(float(lift), 2),
        "free_delivery_night_orders": int(night_by_g.loc["free_delivery", "sum"]),
        "control_night_orders": int(night_by_g.loc["control", "sum"]),
        "free_delivery_assigned": int(g["free_delivery"]),
        "control_assigned": int(g["control"]),
    }

    # ---- compare with DuckDB answers -------------------------------------
    with open(OUT / "answers.json") as f:
        dq = json.load(f)["answers"]

    checks: list[dict] = []

    def cmp(qid: str, field: str, duck, pand, atol: float = 0.0) -> None:
        if isinstance(duck, str) or isinstance(pand, str):
            ok = str(duck) == str(pand)
            diff = 0 if ok else 1
        elif isinstance(duck, (int, np.integer)) and isinstance(pand, (int, np.integer)):
            ok = int(duck) == int(pand)
            diff = int(duck) - int(pand)
        else:
            ok = bool(np.isclose(float(duck), float(pand), rtol=1e-9, atol=atol))
            diff = float(duck) - float(pand)
        checks.append({
            "q": qid, "field": field,
            "duckdb": duck if isinstance(duck, str) else float(duck),
            "pandas": pand if isinstance(pand, str) else float(pand),
            "diff": diff, "match": bool(ok),
        })

    cmp("Q1", "delivered_orders", dq["Q1"]["value"], ans["Q1"]["delivered_orders"])
    for i, row in enumerate(dq["Q2"]["value"]):
        cmp("Q2", f"net_gmv[{row['city']}]", row["net_gmv"],
            ans["Q2"]["ranking"][i]["net_gmv"], atol=0.02)
        cmp("Q2", f"rank[{row['city']}]", row["city"], ans["Q2"]["ranking"][i]["city"])
    cmp("Q3", "night_share_pct", dq["Q3"]["value"], ans["Q3"]["night_share_pct"], atol=1e-4)
    cmp("Q3", "night_orders", dq["Q3"]["night_orders"], ans["Q3"]["night_orders"])
    cmp("Q4", "night_aov", dq["Q4"]["value"]["night_aov"], ans["Q4"]["night_aov"], atol=0.02)
    cmp("Q4", "day_aov", dq["Q4"]["value"]["day_aov"], ans["Q4"]["day_aov"], atol=0.02)
    cmp("Q5", "night_on_time_pct", dq["Q5"]["value"]["night_on_time_pct"],
        ans["Q5"]["night_on_time_pct"], atol=0.02)
    cmp("Q5", "day_on_time_pct", dq["Q5"]["value"]["day_on_time_pct"],
        ans["Q5"]["day_on_time_pct"], atol=0.02)
    cmp("Q6", "night_margin_per_order", dq["Q6"]["value"]["night_margin_per_order"],
        ans["Q6"]["night_margin_per_order"], atol=0.02)
    cmp("Q6", "day_margin_per_order", dq["Q6"]["value"]["day_margin_per_order"],
        ans["Q6"]["day_margin_per_order"], atol=0.02)
    cmp("Q6", "night_store_cost", dq["Q6"]["value"]["night_store_cost"],
        ans["Q6"]["night_store_cost"])
    cmp("Q7", "worst_city", dq["Q7"]["value"]["worst_city"], ans["Q7"]["worst_city"])
    cmp("Q7", "worst_margin", dq["Q7"]["value"]["worst_margin_per_night_order"],
        ans["Q7"]["worst_margin_per_night_order"], atol=0.02)
    cmp("Q8", "night_repeat_rate_pct", dq["Q8"]["value"],
        ans["Q8"]["night_repeat_rate_pct"], atol=0.02)
    cmp("Q9", "night_refund_rate_pct", dq["Q9"]["value"]["night_refund_rate_pct"],
        ans["Q9"]["night_refund_rate_pct"], atol=0.002)
    cmp("Q9", "day_refund_rate_pct", dq["Q9"]["value"]["day_refund_rate_pct"],
        ans["Q9"]["day_refund_rate_pct"], atol=0.002)
    cmp("Q10", "duplicate_rows_removed", dq["Q10"]["value"],
        ans["Q10"]["duplicate_rows_removed"])
    cmp("Q10", "exact_duplicate_rows", dq["Q10"]["exact_duplicate_rows"],
        ans["Q10"]["exact_duplicate_rows"])
    cmp("Q10", "repeated_order_id_rows", dq["Q10"]["repeated_order_id_rows"],
        ans["Q10"]["repeated_order_id_rows"])
    cmp("Q10", "refund_dup_rows_removed", dq["Q10"]["refund_dup_rows_removed"],
        ans["Q10"]["refund_dup_rows_removed"])
    cmp("Q11", "utc_stamped_raw_rows", dq["Q11"]["value"], ans["Q11"]["utc_stamped_raw_rows"])
    cmp("Q12", "free_delivery_per_user", dq["Q12"]["value"]["free_delivery_per_user"],
        ans["Q12"]["free_delivery_per_user"], atol=1e-4)
    cmp("Q12", "control_per_user", dq["Q12"]["value"]["control_per_user"],
        ans["Q12"]["control_per_user"], atol=1e-4)
    cmp("Q12", "lift_pct", dq["Q12"]["value"]["lift_pct"], ans["Q12"]["lift_pct"], atol=0.02)

    all_match = all(c["match"] for c in checks)
    report = {
        "all_match": all_match,
        "n_checks": len(checks),
        "n_failed": sum(1 for c in checks if not c["match"]),
        "checks": checks,
        "pandas_answers": ans,
        "notes": ("Independent pandas pipeline: raw concat -> UTC/IST parse -> city map -> "
                  "drop_duplicates -> order_id dedup -> drop test -> DELIVERED only; "
                  "refunds linked to base order; store calendar = night_enabled stores x "
                  "nights between launch and last raw timestamp date."),
    }
    with open(OUT / "verification.json", "w") as f:
        json.dump(report, f, indent=2, default=str)
    for c in checks:
        if not c["match"]:
            print("MISMATCH:", c)
    print(f"verification: {len(checks)} checks, {report['n_failed']} failed")
    return all_match


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
