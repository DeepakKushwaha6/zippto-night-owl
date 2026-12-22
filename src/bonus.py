"""bonus.py - bonus analyses (run only after all mandatory items pass).

(a) Day-order spillover of night users: within-user baseline + matched
    non-night users. Explicitly descriptive, no causal claim.
(b) 4-week night demand forecast by city with backtest vs a naive baseline
    and 95% prediction intervals.
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd
from scipy import stats

REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "outputs"
SEED = 42


# ---------------------------------------------------------------- (a)
def spillover() -> dict:
    u = pd.read_parquet(OUT / "exp_user_level.parquet")
    rng = np.random.default_rng(SEED)

    night = u[u.post_night_orders > 0].copy()
    non = u[u.post_night_orders == 0].copy()

    # 1) within night users: day orders pre vs post (their own baseline)
    diff = night.post_day_orders - night.pre_day_orders
    t, p = stats.ttest_rel(night.post_day_orders, night.pre_day_orders)
    se = diff.std(ddof=1) / np.sqrt(len(diff))
    within = {
        "n_night_users": int(len(night)),
        "mean_pre_day_orders": float(night.pre_day_orders.mean()),
        "mean_post_day_orders": float(night.post_day_orders.mean()),
        "mean_change": float(diff.mean()),
        "ci95": [float(diff.mean() - 1.96 * se), float(diff.mean() + 1.96 * se)],
        "p_value": float(p),
        "test": "paired t-test (post - pre day orders within night users)",
        "warning": ("seasonal and secular trends affect everyone; this raw change "
                    "is NOT a treatment effect"),
    }

    # 2) matched non-night users (same city, closest pre-launch day orders,
    #    no replacement, greedy).
    #    IMPORTANT: both sides are sorted by customer_id and THEN shuffled with a
    #    fixed seed. Sorting first makes the result independent of the row order
    #    in the parquet file (DuckDB join output order can vary between runs);
    #    without a shuffle at all, ties in the integer pre_day_orders would be
    #    broken by row index (= customer tenure), which biases matched controls
    #    toward long-tenured, more active customers (caught and fixed - AI_LOG).
    night_s = (night.sort_values("customer_id")
               .sample(frac=1, random_state=SEED).reset_index(drop=True))
    non = (non.sort_values("customer_id")
           .sample(frac=1, random_state=SEED + 1).reset_index(drop=True))
    used: set[str] = set()
    matches = []
    non_idx = {c: g for c, g in non.groupby("city", sort=False)}
    for _, row in night_s.iterrows():
        pool = non_idx.get(row.city)
        if pool is None or len(pool) == 0:
            continue
        cand = pool[~pool.customer_id.isin(used)]
        if cand.empty:
            continue
        j = (cand.pre_day_orders - row.pre_day_orders).abs().idxmin()
        matches.append((row.customer_id, cand.loc[j].customer_id))
        used.add(cand.loc[j].customer_id)
    m_idx = pd.DataFrame(matches, columns=["night_id", "control_id"]).set_index("night_id")
    n_m = night_s.set_index("customer_id").loc[m_idx.index]
    c_m = non.set_index("customer_id").loc[m_idx["control_id"]]
    # post day orders, adjusting for the pair's pre day orders (paired diff of changes)
    d = (n_m.post_day_orders.to_numpy() - n_m.pre_day_orders.to_numpy()) - \
        (c_m.post_day_orders.to_numpy() - c_m.pre_day_orders.to_numpy())
    se = d.std(ddof=1) / np.sqrt(len(d))
    tt, pp = stats.ttest_1samp(d, 0)
    matched = {
        "n_pairs": int(len(d)),
        "mean_diff_in_change": float(d.mean()),
        "ci95": [float(d.mean() - 1.96 * se), float(d.mean() + 1.96 * se)],
        "p_value": float(pp),
        "test": "paired diff-in-change: (post-pre day orders) night vs matched control",
        "matching": "same city, nearest pre-launch day orders, greedy without replacement",
        "warning": ("observational match on observables only; unobserved "
                    "differences remain - NOT a causal estimate"),
    }

    # 3) raw comparison (the naive number we refuse to interpret causally)
    raw = {
        "night_users_post_day_orders": float(night.post_day_orders.mean()),
        "non_night_users_post_day_orders": float(non.post_day_orders.mean()),
        "warning": "raw comparison - confounded; shown only for contrast",
    }
    return {"within_night_users": within, "matched_comparison": matched,
            "raw_comparison": raw}


# ---------------------------------------------------------------- (b)
def forecast() -> dict:
    hist = pd.read_parquet(OUT / "bonus_weekly_night_city.parquet")
    cities = sorted(hist.city.unique())
    by_city: dict = {}
    backtests = []
    for city in cities:
        h = hist[hist.city == city].sort_values("week_index")
        x = h.week_index.to_numpy(float)
        y = h.n_night_orders.to_numpy(float)

        def fit_predict(xtr, ytr, xnew):
            n = len(xtr)
            xb, yb = xtr.mean(), ytr.mean()
            sxx = ((xtr - xb) ** 2).sum()
            b1 = ((xtr - xb) * (ytr - yb)).sum() / sxx
            b0 = yb - b1 * xb
            resid = ytr - (b0 + b1 * xtr)
            s = np.sqrt((resid ** 2).sum() / (n - 2))
            out = []
            for xn in np.atleast_1d(xnew):
                se_fit = s * np.sqrt(1 + 1 / n + (xn - xb) ** 2 / sxx)
                tcrit = stats.t.ppf(0.975, n - 2)
                pt = b0 + b1 * xn
                out.append((pt, pt - tcrit * se_fit, pt + tcrit * se_fit))
            return out, (b0, b1, s)

        # backtest: train 8-13, predict 14-15; naive = last training value
        tr = x <= 13
        preds, _ = fit_predict(x[tr], y[tr], x[~tr])
        naive_v = y[tr][-1]
        for i, xn in enumerate(x[~tr]):
            pt, lo, hi = preds[i]
            actual = y[~tr][i]
            backtests.append({
                "city": city, "week_index": int(xn), "actual": float(actual),
                "model": float(pt), "naive": float(naive_v),
                "model_err": float(pt - actual), "naive_err": float(naive_v - actual),
                "model_abs_err": float(abs(pt - actual)),
                "naive_abs_err": float(abs(naive_v - actual)),
                "model_covered": bool(lo <= actual <= hi),
            })

        # final model on all8 weeks -> next 4 weeks (16..19)
        fc, (b0, b1, s) = fit_predict(x, y, [16, 17, 18, 19])
        by_city[city] = {
            "history": h[["week_index", "n_night_orders"]].to_dict("records"),
            "forecast": [{"week_index": 16 + i, "point": round(p, 1),
                          "lo": round(lo, 1), "hi": round(hi, 1)}
                         for i, (p, lo, hi) in enumerate(fc)],
            "slope_per_week": float(b1),
            "residual_sd": float(s),
            "model": "OLS linear trend on weekly night orders, classical 95% PI",
        }

    bt = pd.DataFrame(backtests)
    wmape_model = bt.model_abs_err.sum() / bt.actual.sum()
    wmape_naive = bt.naive_abs_err.sum() / bt.actual.sum()
    return {
        "by_city": by_city,
        "backtest": {
            "train_weeks": "8-13", "test_weeks": "14-15",
            "wmape_model": float(wmape_model),
            "wmape_naive": float(wmape_naive),
            "coverage": float(bt.model_covered.mean()),
            "rows": backtests,
            "naive_definition": "last observed training value carried forward",
            "beats_naive": bool(wmape_model < wmape_naive),
        },
        "limits": ("only 8 since-launch weeks; linear trend extrapolated4 weeks; "
                   "intervals assume homoscedastic normal residuals"),
    }


def run() -> dict:
    res = {"spillover": spillover(), "forecast": forecast()}
    with open(OUT / "bonus.json", "w") as f:
        json.dump(res, f, indent=2)
    with open(OUT / "forecast.json", "w") as f:
        json.dump(res["forecast"], f, indent=2)
    return res


if __name__ == "__main__":
    r = run()
    print("spillover within:", r["spillover"]["within_night_users"]["mean_change"])
    print("matched:", r["spillover"]["matched_comparison"]["mean_diff_in_change"])
    bt = r["forecast"]["backtest"]
    print(f"forecast WMAPE model={bt['wmape_model']:.3f} naive={bt['wmape_naive']:.3f} "
          f"coverage={bt['coverage']:.2f} beats_naive={bt['beats_naive']}")
