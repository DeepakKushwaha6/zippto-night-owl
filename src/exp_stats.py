"""exp_stats.py - every statistic for the night free-delivery experiment.

Reads only SQL-exported tables (outputs/exp_user_level.parquet,
outputs/exp_user_week.parquet) and writes outputs/experiment_results.json.
Denominator = ALL assigned users in each group (intention to treat).

Tests used and why:
  * SRM                 : exact binomial test on the assigned split (50/50 design).
  * Balance (city)      : chi-square test of independence (categorical).
  * Balance (dates, pre-period metrics): Welch two-sample t-test on user-level
    values (large n, means are the estimand) + standardised mean difference.
  * Binary conversions  : two-proportion z-test, Wald CI on the difference.
  * Count / margin means: Welch t-test (unequal variances) + nonparametric
    user-level bootstrap CI as a robustness check.
  * Per-order AOV       : user-clustered bootstrap (resample users, recompute
    the ratio) because orders within a user are correlated.
  * CUPED               : regression-adjusted difference using the pre-launch
    value of the same metric as covariate (reduces variance, keeps randomisation).
  * Difference-in-differences: group difference of (post - pre) user changes.
  * Novelty/trend       : user x week panel OLS with cluster-robust SEs;
    group x week interaction tests whether the lift grows or fades.
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf

REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "outputs"
SEED = 42
Z95 = 1.959963984540054  # stats.norm.ppf(0.975)


# ---------------------------------------------------------------- helpers
def welch(a_t: np.ndarray, a_c: np.ndarray) -> dict:
    """Welch two-sample t-test: effect = mean_t - mean_c with 95% CI."""
    a_t = np.asarray(a_t, dtype=float)
    a_c = np.asarray(a_c, dtype=float)
    nt, nc = len(a_t), len(a_c)
    mt, mc = a_t.mean(), a_c.mean()
    vt, vc = a_t.var(ddof=1), a_c.var(ddof=1)
    se = np.sqrt(vt / nt + vc / nc)
    diff = mt - mc
    if se == 0:                      # both groups constant and equal
        return {"mean_treatment": float(mt), "mean_control": float(mc),
                "effect": float(diff), "ci_low": float(diff), "ci_high": float(diff),
                "p_value": 1.0, "n_treatment": nt, "n_control": nc, "df": float("inf"),
                "method": "Welch two-sample t-test (zero variance: identical constants)"}
    df = (vt / nt + vc / nc) ** 2 / ((vt / nt) ** 2 / (nt - 1) + (vc / nc) ** 2 / (nc - 1))
    tcrit = stats.t.ppf(0.975, df)
    tstat, p = stats.ttest_ind(a_t, a_c, equal_var=False)
    return {
        "mean_treatment": float(mt), "mean_control": float(mc),
        "effect": float(diff), "ci_low": float(diff - tcrit * se),
        "ci_high": float(diff + tcrit * se), "p_value": float(p),
        "n_treatment": nt, "n_control": nc, "df": float(df),
        "method": "Welch two-sample t-test",
    }


def prop_effect(x_t: int, n_t: int, x_c: int, n_c: int) -> dict:
    """Two-proportion z-test + Wald CI on the difference in proportions."""
    pt, pc = x_t / n_t, x_c / n_c
    diff = pt - pc
    se_u = np.sqrt(pt * (1 - pt) / n_t + pc * (1 - pc) / n_c)
    pp = (x_t + x_c) / (n_t + n_c)
    se_p = np.sqrt(pp * (1 - pp) * (1 / n_t + 1 / n_c))
    z = diff / se_p
    p = 2 * (1 - stats.norm.cdf(abs(z)))
    return {
        "rate_treatment": float(pt), "rate_control": float(pc),
        "effect": float(diff), "ci_low": float(diff - Z95 * se_u),
        "ci_high": float(diff + Z95 * se_u), "p_value": float(p),
        "n_treatment": n_t, "n_control": n_c, "z": float(z),
        "method": "two-proportion z-test, Wald CI",
    }


def bootstrap_mean_diff(a_t, a_c, b: int = 2000, seed: int = SEED) -> dict:
    rng = np.random.default_rng(seed)
    a_t = np.asarray(a_t, dtype=float)
    a_c = np.asarray(a_c, dtype=float)
    diffs = np.empty(b)
    for i in range(b):
        diffs[i] = (rng.choice(a_t, len(a_t), replace=True).mean()
                    - rng.choice(a_c, len(a_c), replace=True).mean())
    return {
        "bootstrap_ci_low": float(np.quantile(diffs, 0.025)),
        "bootstrap_ci_high": float(np.quantile(diffs, 0.975)),
        "bootstrap_p_value": float(2 * min((diffs <= 0).mean(), (diffs >= 0).mean())),
        "bootstrap_reps": b, "seed": seed,
    }


def bootstrap_ratio_diff(gmv_t, ord_t, gmv_c, ord_c, b: int = 2000, seed: int = SEED) -> dict:
    """User-clustered bootstrap for a per-order ratio (AOV): resample users."""
    rng = np.random.default_rng(seed)
    gmv_t, ord_t = np.asarray(gmv_t, float), np.asarray(ord_t, float)
    gmv_c, ord_c = np.asarray(gmv_c, float), np.asarray(ord_c, float)
    diffs = np.empty(b)
    for i in range(b):
        it = rng.integers(0, len(gmv_t), len(gmv_t))
        ic = rng.integers(0, len(gmv_c), len(gmv_c))
        diffs[i] = gmv_t[it].sum() / ord_t[it].sum() - gmv_c[ic].sum() / ord_c[ic].sum()
    return {
        "bootstrap_ci_low": float(np.quantile(diffs, 0.025)),
        "bootstrap_ci_high": float(np.quantile(diffs, 0.975)),
        "bootstrap_p_value": float(2 * min((diffs <= 0).mean(), (diffs >= 0).mean())),
        "bootstrap_reps": b, "seed": seed,
    }


def smd(a_t, a_c) -> float:
    a_t, a_c = np.asarray(a_t, float), np.asarray(a_c, float)
    pooled = np.sqrt((a_t.var(ddof=1) + a_c.var(ddof=1)) / 2)
    return float((a_t.mean() - a_c.mean()) / pooled) if pooled > 0 else 0.0


def cuped(y: np.ndarray, x: np.ndarray, treat: np.ndarray) -> dict:
    """CUPED: adjust y by theta*(x - xbar), then Welch-test the adjustment."""
    varx = np.var(x, ddof=1)
    theta = np.cov(y, x, ddof=1)[0, 1] / varx if varx > 0 else 0.0
    y_adj = y - theta * (x - x.mean())
    res = welch(y_adj[treat], y_adj[~treat])
    res.update({"theta": float(theta), "covariate_mean": float(x.mean()),
                "method": "CUPED (pre-launch covariate) + Welch t-test"})
    return res


# ---------------------------------------------------------------- main run
def run() -> dict:
    users = pd.read_parquet(OUT / "exp_user_level.parquet")
    uw = pd.read_parquet(OUT / "exp_user_week.parquet")
    TREAT, CTRL = "free_delivery", "control"
    t = users[users.experiment_group == TREAT]
    c = users[users.experiment_group == CTRL]
    res: dict = {"design": {"treatment": TREAT, "control": CTRL,
                            "assigned_treatment": int(len(t)),
                            "assigned_control": int(len(c)),
                            "assigned_total": int(len(users)),
                            "denominator": "all assigned users (intention to treat)"}}

    # ---- 1. sample ratio mismatch -------------------------------------
    n_t, n_all = len(t), len(users)
    srm_p = stats.binomtest(n_t, n_all, 0.5).pvalue
    res["srm"] = {"n_treatment": n_t, "n_control": int(len(c)),
                  "expected_share": 0.5, "observed_share": n_t / n_all,
                  "p_value": float(srm_p),
                  "method": "exact binomial test on the 50/50 assignment",
                  "pass_at_5pct": bool(srm_p >= 0.05)}

    # ---- 2. balance -----------------------------------------------------
    balance = {}
    ct = pd.crosstab(users.experiment_group, users.city)
    chi2, p_city, dof, _ = stats.chi2_contingency(ct)
    balance["city"] = {"test": "chi-square on city x group", "p_value": float(p_city),
                       "table": ct.to_dict()}
    signup_ord = pd.to_datetime(users.signup_date).map(pd.Timestamp.toordinal).to_numpy()
    r = welch(signup_ord[t.index], signup_ord[c.index])
    balance["signup_date"] = {"test": r["method"], "p_value": r["p_value"],
                              "mean_treatment_date": str(pd.Timestamp.fromordinal(int(r["mean_treatment"]))),
                              "mean_control_date": str(pd.Timestamp.fromordinal(int(r["mean_control"]))),
                              "effect_days": r["effect"]}
    balance["pre_night_orders"] = {
        "test": "not applicable", "p_value": None,
        "note": ("pre-launch night orders are identically zero for every assigned user "
                 "(night delivery did not exist before 2026-09-28), so there is nothing "
                 "to balance on this variable"),
    }
    for col in ["pre_orders", "pre_gmv", "pre_day_orders"]:
        r = welch(t[col], c[col])
        balance[col] = {"test": r["method"], "p_value": r["p_value"],
                        "mean_treatment": r["mean_treatment"], "mean_control": r["mean_control"],
                        "effect": r["effect"], "smd": smd(t[col], c[col])}
    # pre-launch AOV among users who ordered before launch
    ta, ca = t[t.pre_orders > 0], c[c.pre_orders > 0]
    r = welch(ta.pre_gmv / ta.pre_orders, ca.pre_gmv / ca.pre_orders)
    balance["pre_aov"] = {"test": r["method"], "p_value": r["p_value"],
                          "mean_treatment": r["mean_treatment"], "mean_control": r["mean_control"],
                          "effect": r["effect"], "smd": smd(ta.pre_gmv / ta.pre_orders,
                                                            ca.pre_gmv / ca.pre_orders),
                          "n_treatment": r["n_treatment"], "n_control": r["n_control"]}
    res["balance"] = balance

    # ---- 3. outcome metrics --------------------------------------------
    metrics: dict = {}

    # conversion: any night order since launch (binary)
    m = prop_effect(int(t.any_post_night_order.sum()), len(t),
                    int(c.any_post_night_order.sum()), len(c))
    m["unit"] = "share of assigned users with >=1 night order"
    metrics["night_conversion"] = m

    m = prop_effect(int(t.any_post_order.sum()), len(t),
                    int(c.any_post_order.sum()), len(c))
    m["unit"] = "share of assigned users with >=1 order since launch"
    metrics["any_order_conversion"] = m

    # night orders per assigned user
    m = welch(t.post_night_orders, c.post_night_orders)
    m.update(bootstrap_mean_diff(t.post_night_orders, c.post_night_orders))
    m["lift_pct"] = 100.0 * m["effect"] / m["mean_control"]
    m["unit"] = "night orders per assigned user"
    metrics["night_orders_per_user"] = m

    # AOV user-level (users with >=1 post-launch order)
    ta, ca = t[t.post_orders > 0], c[c.post_orders > 0]
    m = welch(ta.post_gmv / ta.post_orders, ca.post_gmv / ca.post_orders)
    m.update(bootstrap_mean_diff(ta.post_gmv / ta.post_orders, ca.post_gmv / ca.post_orders))
    m["unit"] = "INR per order (user-level AOV, ordering users)"
    metrics["aov_user_level"] = m

    # AOV per order with user-clustered bootstrap
    m = bootstrap_ratio_diff(ta.post_gmv, ta.post_orders, ca.post_gmv, ca.post_orders)
    aov_t = t.post_gmv.sum() / t.post_orders.sum()
    aov_c = c.post_gmv.sum() / c.post_orders.sum()
    m.update({"aov_treatment": float(aov_t), "aov_control": float(aov_c),
              "effect": float(aov_t - aov_c),
              "unit": "INR per order (clustered by user)",
              "method": "user-clustered bootstrap ratio"})
    metrics["aov_per_order_clustered"] = m

    # contribution margin per assigned user (variable margin incl. lost fees)
    m = welch(t.post_margin, c.post_margin)
    m.update(bootstrap_mean_diff(t.post_margin, c.post_margin))
    m["lift_pct"] = 100.0 * m["effect"] / m["mean_control"] if m["mean_control"] else None
    m["unit"] = "INR variable margin per assigned user (incl. lost delivery fees)"
    metrics["margin_per_user"] = m

    # margin per assigned user including allocated fixed night store cost
    m = welch(t.post_margin - t.allocated_night_store_cost,
              c.post_margin - c.allocated_night_store_cost)
    m.update(bootstrap_mean_diff(t.post_margin - t.allocated_night_store_cost,
                                 c.post_margin - c.allocated_night_store_cost))
    m["unit"] = "INR margin per assigned user incl. allocated store cost"
    m["allocation_rule"] = ("city night store cost / assigned users in that city; "
                            "the same rule for both groups")
    metrics["margin_per_user_incl_store_cost"] = m

    # night-only margin per user
    m = welch(t.post_night_margin, c.post_night_margin)
    m.update(bootstrap_mean_diff(t.post_night_margin, c.post_night_margin))
    m["unit"] = "INR night variable margin per assigned user"
    metrics["night_margin_per_user"] = m

    # shift check: total orders, day orders, total margin per user
    m = welch(t.post_orders, c.post_orders)
    m.update(bootstrap_mean_diff(t.post_orders, c.post_orders))
    m["unit"] = "total orders per assigned user (shift check)"
    metrics["total_orders_per_user"] = m

    m = welch(t.post_day_orders, c.post_day_orders)
    m.update(bootstrap_mean_diff(t.post_day_orders, c.post_day_orders))
    m["unit"] = "day orders per assigned user (shift check)"
    metrics["day_orders_per_user"] = m

    # delivery fees kept per user (control pays night fee, treatment does not)
    m = welch(t.post_delivery_fees, c.post_delivery_fees)
    m["unit"] = "INR delivery fees collected per assigned user"
    metrics["delivery_fees_per_user"] = m

    res["metrics"] = metrics

    # ---- 4. CUPED + difference-in-differences ---------------------------
    cuped_res = {}
    # pre-launch night orders are identically zero (product did not exist), so the
    # CUPED covariate for night orders is pre-launch TOTAL orders instead.
    y = t.post_night_orders.to_numpy(float)
    yc = c.post_night_orders.to_numpy(float)
    x = t.pre_orders.to_numpy(float)
    xc = c.pre_orders.to_numpy(float)
    treat = np.concatenate([np.ones(len(y)), np.zeros(len(yc))]).astype(bool)
    cuped_res["night_orders_per_user"] = cuped(
        np.concatenate([y, yc]), np.concatenate([x, xc]), treat)
    cuped_res["night_orders_per_user"]["covariate"] = "pre-launch total orders" 

    y = t.post_margin.to_numpy(float)
    yc = c.post_margin.to_numpy(float)
    x = t.pre_margin.to_numpy(float)
    xc = c.pre_margin.to_numpy(float)
    treat = np.concatenate([np.ones(len(y)), np.zeros(len(yc))]).astype(bool)
    cuped_res["margin_per_user"] = cuped(
        np.concatenate([y, yc]), np.concatenate([x, xc]), treat)
    cuped_res["margin_per_user"]["covariate"] = "pre-launch margin" 

    # DiD on user changes. Night DiD is degenerate (pre = 0 for everyone, so the
    # change equals the post value); we run DiD on metrics with a real baseline.
    did = {}
    r = welch(t.post_orders - t.pre_orders, c.post_orders - c.pre_orders)
    r["method"] = "difference-in-differences on user-level (post - pre) total orders"
    did["total_orders_per_user"] = r
    r = welch(t.post_day_orders - t.pre_day_orders, c.post_day_orders - c.pre_day_orders)
    r["method"] = "difference-in-differences on user-level (post - pre) day orders"
    did["day_orders_per_user"] = r
    r = welch(t.post_margin - t.pre_margin, c.post_margin - c.pre_margin)
    r["method"] = "difference-in-differences on user-level (post - pre) margin"
    did["margin_per_user"] = r
    did["night_orders_per_user"] = {
        "method": "not applicable",
        "note": ("pre-launch night orders are identically zero for all users, so a "
                 "night-orders DiD collapses to the simple post-launch difference"),
    }
    res["cuped"] = cuped_res
    res["difference_in_differences"] = did

    # ---- 5. novelty: weekly lift + trend test ---------------------------
    weeks = sorted(uw.week_index.unique())
    weekly = []
    for w in weeks:
        tw = uw[(uw.week_index == w) & (uw.experiment_group == TREAT)]
        cw = uw[(uw.week_index == w) & (uw.experiment_group == CTRL)]
        r = welch(tw.n_night_orders, cw.n_night_orders)
        weekly.append({
            "week_index": int(w),
            "per_user_treatment": r["mean_treatment"],
            "per_user_control": r["mean_control"],
            "effect": r["effect"],
            "lift_pct": 100.0 * r["effect"] / r["mean_control"] if r["mean_control"] else None,
            "ci_low": r["ci_low"], "ci_high": r["ci_high"],
            "p_value": r["p_value"],
        })
    uw2 = uw.copy()
    uw2["week_c"] = uw2.week_index - uw2.week_index.min()
    uw2["treat"] = (uw2.experiment_group == TREAT).astype(int)
    model = smf.ols("n_night_orders ~ treat * week_c", data=uw2).fit(
        cov_type="cluster", cov_kwds={"groups": uw2.customer_id})
    inter = model.params.get("treat:week_c", np.nan)
    inter_p = model.pvalues.get("treat:week_c", np.nan)
    res["novelty"] = {
        "weekly": weekly,
        "trend_test": {
            "model": "user-week panel OLS: night_orders ~ treat * week, "
                     "cluster-robust SE by user",
            "interaction_effect_per_week": float(inter),
            "p_value": float(inter_p),
            "reading": "negative interaction = lift fades over weeks (novelty); "
                       "positive = lift grows",
        },
        "weeks": [int(w) for w in weeks],
    }

    # ---- 6. plain-language significance flags ---------------------------
    sig = {}
    for name, m in metrics.items():
        if "p_value" in m and m["p_value"] is not None:
            sig[name] = bool(m["p_value"] < 0.05)
    res["significant_at_5pct"] = sig

    with open(OUT / "experiment_results.json", "w") as f:
        json.dump(res, f, indent=2, default=str)
    return res


if __name__ == "__main__":
    r = run()
    print("SRM p =", r["srm"]["p_value"])
    for k, v in r["metrics"].items():
        print(f"{k:34s} effect={v.get('effect'):>10.4f}  p={v.get('p_value'):.4g}")
