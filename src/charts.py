"""charts.py - all report figures, drawn from generated outputs only."""
from __future__ import annotations

import json
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "outputs"
FIGS = REPO / "report" / "figs"

NAVY, RED, GREEN, GREY = "#1f3a5f", "#c0392b", "#27865a", "#7f8c8d"


def _save(fig, name: str) -> None:
    FIGS.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGS / name, dpi=140, bbox_inches="tight")
    plt.close(fig)


def run() -> None:
    wf = pd.read_csv(OUT / "waterfall.csv")
    nd = wf[wf["scope"] == "NIGHT_DAY"].set_index("bucket")

    # ---- 1. night vs day waterfall -------------------------------------
    fig, ax = plt.subplots(figsize=(9, 4.2))
    labels = ["net revenue", "- rider", "- packaging", "= variable margin",
              "- night store", "= contribution"]
    for i, (bucket, color) in enumerate([("night (00-04)", RED), ("day (04-24)", GREEN)]):
        r = nd.loc[bucket]
        vals = [r.net_revenue, -r.rider_cost, -r.packaging, r.variable_margin,
                -r.night_store_cost, r.contribution_margin]
        xs = range(len(vals))
        ax.bar([x + (i - 0.5) * 0.38 for x in xs], vals, width=0.38,
               color=color, label=bucket, alpha=0.85)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, fontsize=8, rotation=25, ha="right")
    ax.set_ylabel("INR")
    ax.axhline(0, color="black", lw=0.8)
    ax.set_title("Unit economics since launch: night vs day (INR)")
    ax.legend()
    _save(fig, "fig_waterfall.png")

    # ---- 2. city night margin per order before/after store cost ---------
    a7 = pd.read_csv(OUT / "answer_q7.csv").sort_values("margin_per_night_order")
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    before = a7["order_margin"] / a7["n_orders"]
    after = a7["margin_per_night_order"]
    xs = range(len(a7))
    ax.bar([x - 0.2 for x in xs], before, width=0.4, color=NAVY,
           label="before store cost")
    ax.bar([x + 0.2 for x in xs], after, width=0.4, color=RED,
           label="after store cost")
    ax.set_xticks(list(xs))
    ax.set_xticklabels(a7["city"])
    for x, v in zip(xs, after):
        ax.text(x + 0.2, v - 4, f"{v:.0f}", ha="center", va="top", fontsize=8, color="white")
    ax.axhline(0, color="black", lw=0.8)
    ax.set_ylabel("INR per night order")
    ax.set_title("Contribution margin per night order by city (since launch)")
    ax.legend(fontsize=8)
    _save(fig, "fig_city_night.png")

    # ---- 3. margin per order by hour band -------------------------------
    band = pd.read_csv(OUT / "agg_band.csv")
    band = band[band["since_launch"].astype(str).str.lower().isin(["true", "1"])]
    order = ["00-04", "04-08", "08-12", "12-16", "16-20", "20-24"]
    g = band.groupby("hour_band", as_index=False).agg(
        n=("n_orders", "sum"), margin=("order_margin", "sum"),
        gmv=("gmv", "sum"))
    g["m_per_order"] = g["margin"] / g["n"]
    g["order"] = g["hour_band"].map({b: i for i, b in enumerate(order)})
    g = g.sort_values("order")
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    colors = [RED if b == "00-04" else NAVY for b in g["hour_band"]]
    ax.bar(g["hour_band"], g["m_per_order"], color=colors)
    ax.set_ylabel("INR margin per order (before store cost)")
    ax.set_title("Variable margin per order by hour band (since launch)")
    ax.axhline(0, color="black", lw=0.8)
    _save(fig, "fig_bands.png")

    # ---- 4. experiment weekly lift --------------------------------------
    er = json.loads((OUT / "experiment_results.json").read_text())
    wk = pd.DataFrame(er["novelty"]["weekly"])
    fig, ax = plt.subplots(figsize=(8, 3.4))
    lo = wk["lift_pct"] - 100 * wk["ci_low"] / wk["per_user_control"]
    hi = 100 * wk["ci_high"] / wk["per_user_control"] - wk["lift_pct"]
    ax.errorbar(wk["week_index"], wk["lift_pct"], yerr=[lo, hi],
                fmt="o-", color=NAVY, capsize=3)
    ax.axhline(0, color=GREY, lw=0.8)
    ax.set_xlabel("week (8 = launch week)")
    ax.set_ylabel("night orders/user lift (%)")
    ax.set_title("Free-delivery lift by week with 95% CI (novelty decay)")
    _save(fig, "fig_weekly_lift.png")

    # ---- 5. forecast (bonus) --------------------------------------------
    fp = OUT / "forecast.json"
    if fp.exists():
        fc = json.loads(fp.read_text())
        fig, axes = plt.subplots(2, 2, figsize=(9, 5.6))
        for ax, (city, cdat) in zip(axes.flat, fc["by_city"].items()):
            hist = pd.DataFrame(cdat["history"])
            f = pd.DataFrame(cdat["forecast"])
            ax.plot(hist["week_index"], hist["n_night_orders"], "o-", label="actual")
            ax.plot(f["week_index"], f["point"], "s--", color=RED, label="forecast")
            ax.fill_between(f["week_index"], f["lo"], f["hi"],
                            color=RED, alpha=0.15, label="95% PI")
            ax.set_title(city, fontsize=10)
            ax.set_xlabel("week index")
            ax.legend(fontsize=7)
        fig.suptitle("4-week night demand forecast by city (weeks 16-19)")
        fig.tight_layout()
        _save(fig, "fig_forecast.png")
