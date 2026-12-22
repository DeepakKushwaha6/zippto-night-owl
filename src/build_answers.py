"""build_answers.py - assemble outputs/answers.json from the answer tables.

The JSON is the single source of truth for ANSWERS.md, the PDF report and
the Streamlit dashboard.  No number is typed here: every value is read from
the CSVs exported by sql/08_dashboard_agg.sql, and every query string is
extracted from sql/05_answers.sql so it is literally the SQL that ran.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import pathlib

REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "outputs"

from db import extract_answer_queries  # noqa: E402  (same package)

QUESTIONS = {
    1: "How many delivered orders are there after cleaning (all 16 weeks)?",
    2: "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
    3: "What share of orders since launch are night orders (%)?",
    4: "What is the average order value (GMV) of night orders and of day orders since launch?",
    5: "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?",
    6: "What is the contribution margin per order for night and for day orders since launch (incl. night store cost)?",
    7: "Which city has the most negative contribution margin per night order?",
    8: "What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?",
    9: "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?",
    10: "How many duplicate order rows did you remove?",
    11: "How many raw rows have timestamps stamped in UTC?",
    12: "Experiment: night orders per assigned user, free-delivery vs control, and % lift.",
}

DEFINITIONS = {
    1: ("Delivered orders only, after cleaning: exact duplicates and repeated order_ids removed "
        "(after city/timezone normalisation), test rows removed, CANCELLED excluded, "
        "timestamps in IST. All 16 weeks (2026-08-03 to 2026-11-23 IST).",
        "All cleaned delivered order rows, 16 weeks."),
    2: ("Net GMV = sum(GMV) + sum(refund GMV) where refund GMV is negative; refunds are linked to "
        "their base order's city. Since launch = created_at >= 2026-09-28 00:00 IST, delivered only.",
        "Delivered orders since launch, by canonical city; refunds assigned to the base order's city."),
    3: ("Night = order placed 00:00-04:00 IST. Share = night orders / all orders, since launch.",
        "All delivered orders since launch."),
    4: ("AOV = mean(GMV) per order. Night = 00:04 IST, day = 04:00-24:00 IST, since launch.",
        "Delivered night orders since launch; delivered day orders since launch."),
    5: ("On-time = delivered_minutes <= promised_minutes. Since launch.",
        "Delivered night orders since launch; delivered day orders since launch."),
    6: ("Order margin = 22% x (GMV - discount) + delivery fee - rider cost (by IST hour) - INR 7 "
        "packaging. Night additionally absorbs the fixed night store cost: INR 2,300 x every "
        "night-enabled store x every night since launch, including store-nights with no orders "
        "(built from a store x date calendar, not from orders). Day has no store cost. "
        "Margin per order = contribution / n orders, since launch.",
        "Delivered night orders since launch (denominator includes the full fixed store cost); "
        "delivered day orders since launch."),
    7: ("Per city: (sum of night order margins - that city's night store cost) / night orders, "
        "since launch. Lowest (most negative) wins.",
        "Delivered night orders since launch, by city."),
    8: ("Customers with >= 1 night order since launch; repeat = placed >= 2 night orders since launch.",
        "Distinct customers with at least one night order since launch."),
    9: ("Refund rate = -sum(refund GMV) / sum(GMV) x 100. Refunds are attributed to the base "
        "order's night/day flag and city. Since launch.",
        "GMV of delivered night orders since launch; GMV of delivered day orders since launch."),
    10: ("Rows removed as duplicates: exact full-row copies, plus further rows sharing an "
         "order_id after city/timezone normalisation. Refund rows deduplicated the same way.",
         "All raw rows in orders_part1/2/3.csv.gz (gzip of the three supplied CSV parts)."),
    11: ("Raw rows whose created_at ends in Z (source_system = legacy_pos), i.e. stamped in UTC "
         "before conversion to IST (+5:30).",
         "All raw rows before any cleaning."),
    12: ("Intention to treat: denominator = ALL assigned users in each group (including zero-order "
         "users), numerator = night orders since launch (00:00-04:00 IST). "
         "Lift = (free_delivery per user - control per user) / control per user x 100.",
         "All users assigned to each group (free_delivery, control)."),
}


def _read_csv(name: str) -> list[dict]:
    with open(OUT / name, newline="") as f:
        return list(csv.DictReader(f))


def _f(x) -> float:
    return float(x)


def _i(x) -> int:
    return int(float(x))


def build() -> dict:
    queries = extract_answer_queries()
    answers: dict[str, dict] = {}

    def put(qid: int, value, extra: dict | None = None, unit: str = "") -> None:
        definition, denominator = DEFINITIONS[qid]
        answers[f"Q{qid}"] = {
            "question": QUESTIONS[qid],
            "value": value,
            "unit": unit,
            "definition": definition,
            "denominator": denominator,
            "query": queries[qid],
            **(extra or {}),
        }

    # Q1
    q1 = _read_csv("answer_q1.csv")[0]
    put(1, _i(q1["delivered_orders"]), unit="orders")

    # Q2
    rows = _read_csv("answer_q2.csv")
    ranking = [
        {"rank": i + 1, "city": r["city"], "net_gmv": round(_f(r["net_gmv"]), 2),
         "gmv_gross": round(_f(r["gmv_gross"]), 2), "refund_gmv": round(_f(r["refund_gmv"]), 2),
         "n_orders": _i(r["n_orders"])}
        for i, r in enumerate(rows)
    ]
    put(2, ranking, extra={"top_city": ranking[0]["city"]}, unit="INR")

    # Q3
    q3 = _read_csv("answer_q3.csv")[0]
    put(3, round(_f(q3["night_share_pct"]), 4),
        extra={"night_orders": _i(q3["night_orders"]), "total_orders": _i(q3["total_orders_since_launch"])},
        unit="%")

    # Q4
    q4 = {("night" if r["is_night"] == "true" else "day"): r for r in _read_csv("answer_q4.csv")}
    put(4, {"night_aov": round(_f(q4["night"]["aov"]), 2), "day_aov": round(_f(q4["day"]["aov"]), 2),
            "night_orders": _i(q4["night"]["n_orders"]), "day_orders": _i(q4["day"]["n_orders"])},
        unit="INR")

    # Q5
    q5 = {("night" if r["is_night"] == "true" else "day"): r for r in _read_csv("answer_q5.csv")}
    put(5, {"night_on_time_pct": round(_f(q5["night"]["on_time_pct"]), 2),
            "day_on_time_pct": round(_f(q5["day"]["on_time_pct"]), 2),
            "night_n_on_time": _i(q5["night"]["n_on_time"]), "day_n_on_time": _i(q5["day"]["n_on_time"]),
            "night_orders": _i(q5["night"]["n_orders"]), "day_orders": _i(q5["day"]["n_orders"])},
        unit="%")

    # Q6
    q6 = {("night" if r["is_night"] == "true" else "day"): r for r in _read_csv("answer_q6.csv")}
    put(6, {"night_margin_per_order": round(_f(q6["night"]["margin_per_order"]), 2),
            "day_margin_per_order": round(_f(q6["day"]["margin_per_order"]), 2),
            "night_store_cost": round(_f(q6["night"]["night_store_cost"]), 2),
            "night_orders": _i(q6["night"]["n_orders"]), "day_orders": _i(q6["day"]["n_orders"]),
            "night_contribution": round(_f(q6["night"]["contribution_margin"]), 2),
            "day_contribution": round(_f(q6["day"]["contribution_margin"]), 2)},
        unit="INR per order")

    # Q7
    q7 = sorted(_read_csv("answer_q7.csv"), key=lambda r: _i(r["rank_worst"]))
    put(7, {"worst_city": q7[0]["city"],
            "worst_margin_per_night_order": round(_f(q7[0]["margin_per_night_order"]), 2),
            "by_city": [{"rank": _i(r["rank_worst"]), "city": r["city"],
                         "margin_per_night_order": round(_f(r["margin_per_night_order"]), 2),
                         "n_orders": _i(r["n_orders"]),
                         "order_margin": round(_f(r["order_margin"]), 2),
                         "night_store_cost": round(_f(r["night_store_cost"]), 2)} for r in q7]},
        unit="INR per night order")

    # Q8
    q8 = _read_csv("answer_q8.csv")[0]
    put(8, round(_f(q8["night_repeat_rate_pct"]), 2),
        extra={"customers": _i(q8["customers_with_night_order"]),
               "repeat_customers": _i(q8["customers_with_2plus"])},
        unit="%")

    # Q9
    q9 = {("night" if r["is_night"] == "true" else "day"): r for r in _read_csv("answer_q9.csv")}
    put(9, {"night_refund_rate_pct": round(_f(q9["night"]["refund_rate_pct"]), 3),
            "day_refund_rate_pct": round(_f(q9["day"]["refund_rate_pct"]), 3),
            "night_gmv": round(_f(q9["night"]["gmv"]), 2), "day_gmv": round(_f(q9["day"]["gmv"]), 2),
            "night_refunded": round(-_f(q9["night"]["refunded_gmv"]), 2),
            "day_refunded": round(-_f(q9["day"]["refunded_gmv"]), 2)},
        unit="%")

    # Q10
    q10 = _read_csv("answer_q10.csv")[0]
    put(10, _i(q10["duplicate_rows_removed"]),
        extra={"exact_duplicate_rows": _i(q10["exact_duplicate_rows"]),
               "repeated_order_id_rows": _i(q10["repeated_order_id_rows"]),
               "refund_dup_rows_removed": _i(q10["refund_dup_rows_removed"]),
               "refund_rows_raw": _i(q10["refund_rows_raw"]),
               "refund_rows_distinct": _i(q10["refund_rows_distinct"])},
        unit="rows")

    # Q11
    q11 = _read_csv("answer_q11.csv")[0]
    put(11, _i(q11["utc_stamped_raw_rows"]), unit="rows")

    # Q12
    q12 = {r["experiment_group"]: r for r in _read_csv("answer_q12.csv")}
    put(12, {"free_delivery_per_user": round(_f(q12["free_delivery"]["night_orders_per_user"]), 4),
             "control_per_user": round(_f(q12["control"]["night_orders_per_user"]), 4),
             "lift_pct": round(_f(q12["free_delivery"]["lift_vs_control_pct"]), 2),
             "free_delivery_night_orders": _i(q12["free_delivery"]["n_night_orders"]),
             "control_night_orders": _i(q12["control"]["n_night_orders"]),
             "free_delivery_assigned": _i(q12["free_delivery"]["n_assigned"]),
             "control_assigned": _i(q12["control"]["n_assigned"])},
        unit="night orders per assigned user")

    out = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "night_definition": "00:00 to before 04:00 IST",
        "since_launch_definition": "created_at >= 2026-09-28 00:00 IST",
        "answers": answers,
    }
    with open(OUT / "answers.json", "w") as f:
        json.dump(out, f, indent=2)
    return out


if __name__ == "__main__":
    res = build()
    for k, v in res["answers"].items():
        print(k, "->", str(v["value"])[:120])
