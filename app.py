"""Zippto Night Owl - Streamlit dashboard.

Tabs: Overview (filters + drill-down), Experiment, Data Quality, Answers,
Ask the data (safe parameterised queries; optional LLM mode).

All numbers come from the parquet/JSON files written by `python run_all.py`.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", layout="wide")

REPO = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "src"))

import dash  # noqa: E402

OUT = REPO / "outputs"


@st.cache_resource
def get_dash():
    dash.load()
    return dash


@st.cache_data
def load_json(name: str):
    with open(OUT / name) as f:
        return json.load(f)


@st.cache_data
def load_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(OUT / name)


d = get_dash()

# ------------------------------------------------------------------ filters
st.sidebar.header("Filters")
ALL_CITIES = sorted(d._agg["city"].unique())
ALL_BANDS = ["00-04", "04-08", "08-12", "12-16", "16-20", "20-24"]
# weeks with delivered orders UNION weeks with night store cost (23 Nov has
# store cost but zero delivered orders - dropping it would under-allocate cost)
ALL_WEEKS = sorted(set(int(w) for w in d._agg["week_index"].unique())
                   | set(int(w) for w in d._cost["week_index"].unique()))
ALL_GROUPS = ["control", "free_delivery"]

# every value pre-selected = "All"; deselect to narrow; empty = no rows
cities = st.sidebar.multiselect("City", ALL_CITIES, default=ALL_CITIES)
bands = st.sidebar.multiselect("Hour band (IST)", ALL_BANDS, default=ALL_BANDS)
weeks = st.sidebar.multiselect("Week (0 = first week, launch = week 8)",
                               ALL_WEEKS, default=ALL_WEEKS)
groups = st.sidebar.multiselect("Experiment group", ALL_GROUPS, default=ALL_GROUPS)

if st.sidebar.button("Reset filters"):
    st.rerun()

m = d.metrics(cities=cities, bands=bands, weeks=weeks, groups=groups)

st.title("Zippto Night Owl - are late-night orders making or losing money?")
st.caption(
    "Night = 00:00-04:00 IST. Since launch = 28 Sep 2026. Delivered orders only, "
    "cleaned (duplicates, test rows, city spellings, UTC->IST fixed). "
    "Order margin = 22% x (GMV - discount) + delivery fee - rider cost - INR 7 packaging."
)

tab_overview, tab_exp, tab_dq, tab_ans, tab_ask = st.tabs(
    ["Overview", "Experiment", "Data quality", "12 answers", "Ask the data"]
)

# ------------------------------------------------------------------ overview
with tab_overview:
    if m["empty"]:
        st.info("No orders for this selection. Widen the filters.")
    else:
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("Orders", f"{m['orders']:,}")
        c2.metric("GMV", f"INR {m['gmv']:,.0f}")
        c3.metric("AOV", f"INR {m['aov']:,.0f}")
        if m["margin_per_order_incl_store_cost"] is not None:
            c4.metric("Margin / order", f"INR {m['margin_per_order_incl_store_cost']:,.2f}",
                      help="after the fixed night store cost")
        else:
            c4.metric("Margin / order", f"INR {m['margin_per_order']:,.2f}",
                      help="before night store cost (see note below)")
        c5.metric("Repeat rate", f"{m['repeat_rate_pct']:.1f}%")
        c6.metric("On-time", f"{m['on_time_pct']:.1f}%")

        st.caption(f"Night store cost: {m['store_cost_rule']}.")
        if m["store_cost"] is None:
            st.caption("**Night store cost: NOT allocated to a single experiment "
                       "group** - the fixed cost is identical for both arms.")
        elif m["store_cost"]:
            st.caption(f"Night store cost in scope: INR {m['store_cost']:,.0f} "
                       f"(margin/order after cost = "
                       f"INR {m['margin_per_order_incl_store_cost']:,.2f})")

        left, right = st.columns(2)
        with left:
            st.subheader("Waterfall by night/day (since launch)")
            wf = load_csv("waterfall.csv")
            nd = wf[wf["scope"] == "NIGHT_DAY"].set_index("bucket")
            st.dataframe(
                nd[["n_orders", "gmv", "discount", "net_revenue", "rider_cost",
                    "packaging", "variable_margin", "night_store_cost",
                    "contribution_margin"]].round(0),
                width='stretch',
            )
            night_row = nd[nd.index.str.startswith("night")].iloc[0]
            st.caption(
                f"Night: variable margin INR {night_row['variable_margin']:,.0f} "
                f"before store cost, INR {night_row['contribution_margin']:,.0f} "
                f"after - per order "
                f"INR {night_row['variable_margin']/night_row['n_orders']:,.2f} -> "
                f"INR {night_row['contribution_margin']/night_row['n_orders']:,.2f}."
            )
        with right:
            st.subheader("Orders & margin by city (since launch)")
            city = load_csv("agg_city_nd.csv")
            city = city[city["since_launch"]].groupby("city", as_index=False).agg(
                orders=("n_orders", "sum"), gmv=("gmv", "sum"),
                margin=("order_margin", "sum"))
            city["margin_per_order"] = (city["margin"] / city["orders"]).round(2)
            st.dataframe(city, width='stretch', hide_index=True)

        st.subheader("Drill-down: city -> store -> hour band -> orders")
        dc1, dc2, dc3 = st.columns(3)
        scope = d.filter_agg(cities=cities, bands=bands, weeks=weeks, groups=groups)
        city_opts = sorted(scope["city"].unique()) if len(scope) else []
        sel_city = dc1.selectbox("City", city_opts) if city_opts else None
        if sel_city:
            s1 = scope[scope["city"] == sel_city]
            store_opts = sorted(s1["store_id"].unique())
            sel_store = dc2.selectbox("Store", store_opts)
            s2 = s1[s1["store_id"] == sel_store]
            band_opts = sorted(s2["hour_band"].unique())
            sel_band = dc3.selectbox("Hour band", band_opts)
            oscope = d.filter_orders(cities=[sel_city], bands=[sel_band],
                                     weeks=weeks, groups=groups)
            oscope = oscope[oscope["store_id"] == sel_store]
            st.caption(f"{len(oscope):,} orders in {sel_store} ({sel_city}, band {sel_band})")
            st.dataframe(
                oscope[["order_id", "customer_id", "created_at_ist", "gmv",
                        "discount", "delivery_fee", "order_margin", "on_time",
                        "experiment_group"]]
                .sort_values("created_at_ist", ascending=False).head(500),
                width='stretch', hide_index=True,
            )
        else:
            st.info("No rows for this selection.")

# ------------------------------------------------------------------ experiment
with tab_exp:
    er = load_json("experiment_results.json")
    st.subheader("Night free-delivery experiment (intention to treat)")
    st.caption(f"Denominator = ALL assigned users: "
               f"{er['design']['assigned_treatment']:,} free_delivery vs "
               f"{er['design']['assigned_control']:,} control.")

    s1, s2 = st.columns(2)
    with s1:
        st.markdown("**Sample ratio mismatch**")
        st.write(f"observed share {er['srm']['observed_share']:.4f} vs 0.5 expected, "
                 f"binomial p = {er['srm']['p_value']:.3f} "
                 f"-> {'PASS' if er['srm']['pass_at_5pct'] else 'FAIL'}")
    with s2:
        st.markdown("**Balance (pre-launch covariates)**")
        bal = []
        for k, v in er["balance"].items():
            if v.get("p_value") is None:
                bal.append({"check": k, "p_value": "-", "note": v.get("note", "")})
            else:
                bal.append({"check": k, "p_value": f"{v['p_value']:.4g}",
                            "smd": (f"{v['smd']:.4g}"
                                    if v.get("smd") is not None else "")})
        st.dataframe(pd.DataFrame(bal), hide_index=True, width='stretch')
        st.caption("city, pre-orders, pre-GMV, pre-AOV are balanced (p > 0.05). "
                   "signup date differs slightly (p = 0.009, ~3 days) - noted as a risk.")

    st.subheader("Outcomes (treatment - control, 95% CI, p-value)")
    rows = []
    labels = {
        "night_conversion": "Night conversion (% of users with >=1 night order)",
        "any_order_conversion": "Any-order conversion",
        "night_orders_per_user": "Night orders per assigned user",
        "aov_user_level": "AOV (user-level, INR)",
        "aov_per_order_clustered": "AOV (per order, user-clustered, INR)",
        "margin_per_user": "Contribution margin per assigned user (INR, incl. lost fees)",
        "margin_per_user_incl_store_cost": "Margin per user incl. allocated store cost (INR)",
        "night_margin_per_user": "Night margin per assigned user (INR)",
        "total_orders_per_user": "Total orders per user (shift check)",
        "day_orders_per_user": "Day orders per user (shift check)",
        "delivery_fees_per_user": "Delivery fees collected per user (INR)",
    }
    for k, lab in labels.items():
        v = er["metrics"][k]
        lo = v.get("ci_low", v.get("bootstrap_ci_low"))
        hi = v.get("ci_high", v.get("bootstrap_ci_high"))
        p = v.get("p_value")
        sig = "yes" if (p is not None and p < 0.05) else "no"
        rows.append({"metric": lab,
                     "treatment": round(v.get("mean_treatment", v.get("rate_treatment",
                                       v.get("aov_treatment", float("nan")))), 4),
                     "control": round(v.get("mean_control", v.get("rate_control",
                                     v.get("aov_control", float("nan")))), 4),
                     "effect": round(v.get("effect", float("nan")), 4),
                     "ci95": f"[{lo:.4f}, {hi:.4f}]",
                     "p": f"{p:.2g}" if p is not None else "-",
                     "significant@5%": sig})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')

    st.markdown(
        f"- Night orders per user: **+{er['metrics']['night_orders_per_user']['lift_pct']:.1f}%** "
        f"(highly significant), but contribution margin per user is "
        f"**INR {er['metrics']['margin_per_user']['effect']:.2f}** "
        f"(95% CI {er['metrics']['margin_per_user']['ci_low']:.1f} to "
        f"{er['metrics']['margin_per_user']['ci_high']:.1f}, "
        f"p = {er['metrics']['margin_per_user']['p_value']:.3f}) - free delivery "
        f"loses money net of the extra orders."
    )
    day = er["metrics"]["day_orders_per_user"]
    st.markdown(
        f"- Shift check: day orders/user effect "
        f"{day['effect']:+.3f} (p = {day['p_value']:.2f}) - no significant "
        f"cannibalisation of day orders; total orders/user "
        f"{er['metrics']['total_orders_per_user']['effect']:+.3f} "
        f"(p = {er['metrics']['total_orders_per_user']['p_value']:.2g})."
    )

    st.subheader("CUPED and difference-in-differences")
    cd = []
    for k, v in er["cuped"].items():
        cd.append({"method": f"CUPED ({v.get('covariate')})", "metric": k,
                   "effect": f"{v['effect']:.4g}",
                   "ci95": f"[{v['ci_low']:.3f}, {v['ci_high']:.3f}]",
                   "p": f"{v['p_value']:.2g}"})
    for k, v in er["difference_in_differences"].items():
        if "effect" in v:
            cd.append({"method": "DiD", "metric": k, "effect": f"{v['effect']:.4g}",
                       "ci95": f"[{v['ci_low']:.3f}, {v['ci_high']:.3f}]",
                       "p": f"{v['p_value']:.2g}"})
        else:
            cd.append({"method": "DiD", "metric": k, "effect": "-",
                       "ci95": v.get("note", ""), "p": "-"})
    st.dataframe(pd.DataFrame(cd), hide_index=True, width='stretch')

    st.subheader("Novelty: weekly lift since launch")
    wk = pd.DataFrame(er["novelty"]["weekly"])
    st.dataframe(wk.round(4), hide_index=True, width='stretch')
    tt = er["novelty"]["trend_test"]
    st.caption(f"Trend test: {tt['model']} -> interaction "
               f"{tt['interaction_effect_per_week']:+.5f} per week, "
               f"p = {tt['p_value']:.2g}. {tt['reading']}")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(8, 3.2))
        ax.errorbar(wk["week_index"],
                    wk["lift_pct"],
                    yerr=[wk["lift_pct"] - 100 * wk["ci_low"] / wk["per_user_control"],
                          100 * wk["ci_high"] / wk["per_user_control"] - wk["lift_pct"]],
                    fmt="o-", capsize=3)
        ax.axhline(0, color="grey", lw=0.8)
        ax.set_xlabel("week index (8 = launch week)")
        ax.set_ylabel("night orders/user lift (%)")
        ax.set_title("Free-delivery lift by week (95% CI)")
        st.pyplot(fig)
    except Exception as e:  # pragma: no cover
        st.caption(f"(chart unavailable: {e})")

    st.subheader("Ways this result could be wrong")
    st.markdown(
        "- **Signup-date imbalance** (p = 0.009): treatment users signed up ~3 days "
        "earlier on average; pre-order/GMV balance and CUPED reduce this concern but "
        "do not eliminate it.\n"
        "- **Novelty**: the lift decays to ~0 by week 15 - an 8-week average overstates "
        "the steady state.\n"
        "- **Multiple comparisons**: ~11 outcome tests without correction; the headline "
        "night-orders result is far too strong (p ~ 1e-10) to be a fluke, but marginal "
        "results (margin p ~ 0.02) should be treated cautiously.\n"
        "- **Only 8 complete weeks**; the last calendar week is a partial day, excluded.\n"
        "- **Margin is variable margin only** (store cost is fixed and identical across "
        "arms, so it cannot explain the between-group difference).\n"
        "- **Retention/LTV not measured**: free delivery may pay back later; this "
        "analysis only sees 8 weeks of contribution.\n"
        "- **Refunds are attributed to the original order**; refund timing after the "
        "window edge is negligible here (0 orphan refunds)."
    )

# ------------------------------------------------------------------ data quality
with tab_dq:
    st.subheader("Cleaning pipeline (row-count reconciliation)")
    st.dataframe(load_csv("dq_steps.csv"), hide_index=True, width='stretch')
    st.subheader("Checks (value must equal expected)")
    st.dataframe(load_csv("dq_checks.csv"), hide_index=True, width='stretch')
    st.subheader("Duplicate handling: alternative rules")
    st.dataframe(load_csv("dq_dedup_rules.csv"), hide_index=True, width='stretch')
    st.subheader("What differed between repeated order_ids")
    st.dataframe(load_csv("dq_dup_differences.csv"), hide_index=True,
                 width='stretch')
    st.subheader("Independent verification (pandas vs DuckDB)")
    ver = load_json("verification.json")
    st.write(f"{ver['n_checks']} checks, {ver['n_failed']} failed -> "
             f"{'ALL MATCH' if ver['all_match'] else 'MISMATCH'}")
    _vdf = pd.DataFrame(ver["checks"])
    # duckdb/pandas columns mix numbers and text; render as text for Arrow
    for _c in _vdf.columns:
        if _c not in ("check", "match"):
            _vdf[_c] = _vdf[_c].map(lambda v: f"{v:,}" if isinstance(v, float) else str(v))
    st.dataframe(_vdf, hide_index=True, width='stretch')

# ------------------------------------------------------------------ answers
with tab_ans:
    ans = load_json("answers.json")["answers"]
    for qid in [f"Q{i}" for i in range(1, 13)]:
        a = ans[qid]
        with st.expander(f"{qid}: {a['question']}", expanded=False):
            st.write(f"**Answer:** {a['value']} ({a['unit']})")
            st.caption(f"Definition: {a['definition']}")
            st.caption(f"Denominator: {a['denominator']}")
            st.code(a["query"], language="sql")

# ------------------------------------------------------------------ ask the data
ASK_TABLES = {
    **{f"answer_q{i}": f"answer_q{i}.csv" for i in range(1, 13)},
    "agg_dashboard": "agg_dashboard.parquet",
    "agg_city_nd": "agg_city_nd.csv",
    "exp_weekly_group": "exp_weekly_group.parquet",
    "night_store_cost_totals": "night_store_cost_totals.csv",
}

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_DEFAULT_MODEL = "openai/gpt-4o-mini"
OPENROUTER_REFERER = "https://github.com/DeepakKushwaha6/zippto-night-owl"
LLM_SESSION_LIMIT = 20
LLM_COOLDOWN_SEC = 2.0

_BANNED_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|ATTACH|DETACH|COPY|PRAGMA|CREATE|"
    r"INSTALL|LOAD|EXPORT|IMPORT|CALL|GRANT|TRUNCATE|REPLACE|"
    r"READ_CSV|READ_PARQUET|READ_JSON|PARQUET_SCAN|GLOB)\b",
    re.I,
)
_CLAUSE_STOP_RE = re.compile(
    r"^(WHERE|GROUP|HAVING|ORDER|LIMIT|OFFSET|UNION|INTERSECT|EXCEPT|"
    r"ON|USING|INNER|LEFT|RIGHT|FULL|CROSS|NATURAL|JOIN|SET|VALUES|WINDOW)$",
    re.I,
)


def _extract_cte_names(sql_no_strings: str) -> set[str]:
    """Collect CTE names declared in a leading WITH clause at depth 0."""
    m = re.match(r"^\s*WITH(?:\s+RECURSIVE)?\b", sql_no_strings, re.I)
    if not m:
        return set()
    ctes: set[str] = set()
    pos = m.end()
    n = len(sql_no_strings)
    while pos < n:
        while pos < n and sql_no_strings[pos].isspace():
            pos += 1
        ident = re.match(r"([a-zA-Z_][a-zA-Z0-9_]*)", sql_no_strings[pos:])
        if not ident:
            break
        name = ident.group(1).lower()
        pos += ident.end()
        while pos < n and sql_no_strings[pos].isspace():
            pos += 1
        if pos < n and sql_no_strings[pos] == "(":
            depth = 1
            pos += 1
            while pos < n and depth > 0:
                if sql_no_strings[pos] == "(":
                    depth += 1
                elif sql_no_strings[pos] == ")":
                    depth -= 1
                pos += 1
            while pos < n and sql_no_strings[pos].isspace():
                pos += 1
        as_m = re.match(r"AS\b", sql_no_strings[pos:], re.I)
        if not as_m:
            break
        ctes.add(name)
        pos += as_m.end()
        while pos < n and sql_no_strings[pos].isspace():
            pos += 1
        if pos < n and re.match(r"(?:NOT\s+)?MATERIALIZED\b", sql_no_strings[pos:], re.I):
            mm = re.match(r"(?:NOT\s+)?MATERIALIZED\b", sql_no_strings[pos:], re.I)
            pos += mm.end()
            while pos < n and sql_no_strings[pos].isspace():
                pos += 1
        if pos >= n or sql_no_strings[pos] != "(":
            break
        depth = 1
        pos += 1
        while pos < n and depth > 0:
            if sql_no_strings[pos] == "(":
                depth += 1
            elif sql_no_strings[pos] == ")":
                depth -= 1
            pos += 1
        while pos < n and sql_no_strings[pos].isspace():
            pos += 1
        if pos < n and sql_no_strings[pos] == ",":
            pos += 1
            continue
        break
    return ctes


def _extract_table_refs(sql_no_strings: str) -> tuple[bool, list[str], str]:
    """Extract table names after FROM and JOIN (excluding EXTRACT/TRIM/SUBSTRING)."""
    cleaned = re.sub(
        r"\b(?:EXTRACT|TRIM|SUBSTRING)\s*\([^()]*\)",
        " ",
        sql_no_strings,
        flags=re.I,
    )
    refs: list[str] = []
    for m in re.finditer(r"\b(?:FROM|JOIN)\s+", cleaned, re.I):
        rest = cleaned[m.end():]
        if rest.lstrip().startswith("("):
            continue
        seg = rest
        # scan comma-separated table items until a clause boundary or ')'
        pos = 0
        while pos < len(seg):
            while pos < len(seg) and seg[pos].isspace():
                pos += 1
            if pos >= len(seg) or seg[pos] == ")":
                break
            if seg[pos] == "(":
                break
            tok_m = re.match(
                r'([a-zA-Z_"`\[][a-zA-Z0-9_."`\[\]]*)', seg[pos:]
            )
            if not tok_m:
                break
            raw_tok = tok_m.group(1)
            if _CLAUSE_STOP_RE.match(raw_tok):
                break
            after = seg[pos + tok_m.end():].lstrip()
            if after.startswith("("):
                return False, refs, f"Table function or call not allowed: {raw_tok}"
            if "." in raw_tok:
                return False, refs, f"Schema-qualified table not allowed: {raw_tok}"
            refs.append(raw_tok.strip('"`[]').lower())
            pos += tok_m.end()
            # skip optional alias: [AS] alias
            alias_m = re.match(
                r"\s+(?:AS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)\b", seg[pos:], re.I
            )
            if alias_m and not _CLAUSE_STOP_RE.match(alias_m.group(1)):
                pos += alias_m.end()
            while pos < len(seg) and seg[pos].isspace():
                pos += 1
            if pos < len(seg) and seg[pos] == ",":
                pos += 1
                continue
            break
    return True, refs, ""


def validate_ask_sql(
    raw_sql: str, allowed_tables: set[str] | frozenset[str] | dict = ASK_TABLES
) -> tuple[bool, str, str]:
    """Validate LLM-generated SQL and enforce LIMIT 500 when missing.

    Returns (is_valid, validated_sql, error_reason).
    """
    sql = (raw_sql or "").strip()
    if sql.startswith("```"):
        sql = re.sub(r"^```(?:sql)?\s*", "", sql, flags=re.I)
        sql = re.sub(r"\s*```$", "", sql).strip()
    if not sql:
        return False, sql, "Empty SQL statement."
    if ";" in sql:
        return False, sql, "Semicolons and multiple statements are not allowed."
    if "--" in sql or "/*" in sql or "*/" in sql:
        return False, sql, "SQL comments are not allowed."
    if not re.match(r"^(SELECT|WITH)\b", sql, re.I):
        return False, sql, "Only a single SELECT or WITH query is allowed."
    if _BANNED_SQL_RE.search(sql):
        return False, sql, "Disallowed SQL keyword detected."

    sql_no_strings = re.sub(r"'(?:[^']|'')*'", "''", sql)
    allowed_set = {t.lower() for t in allowed_tables}
    cte_names = _extract_cte_names(sql_no_strings)
    ok_refs, refs, ref_err = _extract_table_refs(sql_no_strings)
    if not ok_refs:
        return False, sql, ref_err
    bad_tables = [t for t in refs if t not in allowed_set and t not in cte_names]
    if bad_tables:
        return False, sql, f"Unknown or disallowed table(s): {', '.join(bad_tables)}"

    if not re.search(r"\bLIMIT\s+\d+(?:\s+OFFSET\s+\d+)?\s*$", sql, re.I):
        sql = f"{sql}\nLIMIT 500"
    return True, sql, ""


@st.cache_resource(show_spinner=False)
def ask_frames() -> dict[str, pd.DataFrame]:
    frames = {}
    for name, fname in ASK_TABLES.items():
        f = OUT / fname
        frames[name] = pd.read_parquet(f) if fname.endswith(".parquet") else pd.read_csv(f)
    return frames


def build_ask_schema_prompt(frames: dict[str, pd.DataFrame]) -> str:
    """Build the system prompt listing the exact loaded tables and columns."""
    schema_lines = [f"- {name}({', '.join(df.columns)})" for name, df in frames.items()]
    return (
        "Translate the user question into exactly one read-only SQL SELECT "
        "statement (or WITH ... SELECT) over ONLY these tables and columns:\n"
        + "\n".join(schema_lines)
        + "\nRules: output only raw SQL with no explanation, no markdown, no "
        "code fences, no comments, and no trailing semicolon."
    )


@st.cache_resource(show_spinner=False)
def ask_connection():
    """In-memory, read-only query engine built from the committed output files.

    Uses DuckDB when it is installed, otherwise Python's built-in sqlite3, so
    the tab works on Streamlit Cloud without the (git-ignored) .duckdb file.
    """
    frames = ask_frames()
    try:
        import duckdb

        con = duckdb.connect(":memory:")
        for name, df in frames.items():
            con.register(name, df)
        return "duckdb", con
    except Exception:
        import sqlite3

        con = sqlite3.connect(":memory:", check_same_thread=False)
        for name, df in frames.items():
            df.to_sql(name, con, index=False)
        return "sqlite", con


def run_ask_sql(sql: str) -> pd.DataFrame:
    kind, con = ask_connection()
    if kind == "duckdb":
        return con.execute(sql).df()
    sql = re.sub(r"(\w+)::DOUBLE", r"CAST(\1 AS REAL)", sql)
    return pd.read_sql_query(sql, con)


def _call_openrouter(question: str, api_key: str, model: str, system_prompt: str) -> str:
    """Call OpenRouter chat completions and return raw SQL content."""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question},
        ],
        "temperature": 0,
        "max_tokens": 300,
    }
    req = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": OPENROUTER_REFERER,
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    choices = data.get("choices") or []
    content = (choices[0].get("message", {}).get("content") or "").strip() if choices else ""
    if not content:
        raise ValueError("empty response")
    return content


with tab_ask:
    st.subheader("Ask the data")
    st.caption("Safe, parameterised questions - fixed read-only SQL, no API key needed.")
    qs = pd.read_parquet(OUT / "ask_questions.parquet")
    choice = st.selectbox("Question", qs["question"].tolist())
    row = qs[qs["question"] == choice].iloc[0]
    sql = row["sql_text"]
    params = str(row["params"])
    city_sel = band_sel = None
    if "city" in params:
        city_sel = st.selectbox("City", ["ALL"] + ALL_CITIES)
        band_sel = st.selectbox("Hour band", ["ALL"] + ALL_BANDS)
        # four placeholders: first two are the city, last two the hour band
        sql = sql.replace("?", f"'{city_sel}'", 2)
        sql = sql.replace("?", f"'{band_sel}'", 2)
    st.code(sql, language="sql")
    try:
        res = run_ask_sql(sql)
        st.dataframe(res, width='stretch', hide_index=True, height=400)
    except Exception as e:
        st.error(f"Query failed: {e}")

    st.divider()
    st.subheader("Optional LLM mode")
    try:
        key = str(st.secrets["OPENROUTER_API_KEY"]).strip()
        have_key = bool(key)
    except Exception:
        key = ""
        have_key = False
    if not have_key:
        st.caption("No API key found in Streamlit secrets (`OPENROUTER_API_KEY`). "
                   "The safe questions above work without any key.")
    else:
        try:
            model_name = str(st.secrets["OPENROUTER_MODEL"]).strip() or OPENROUTER_DEFAULT_MODEL
        except Exception:
            model_name = OPENROUTER_DEFAULT_MODEL
        st.session_state.setdefault("llm_ask_count", 0)
        st.session_state.setdefault("llm_last_ts", 0.0)
        st.caption(
            f"OpenRouter model: `{model_name}` | "
            f"Session questions used: {st.session_state['llm_ask_count']}/{LLM_SESSION_LIMIT}"
        )
        free = st.text_area("Or ask in free text (read-only SELECT only):",
                            placeholder="which city has the most night orders?")
        if st.button("Run question") and free.strip():
            now = time.time()
            if st.session_state["llm_ask_count"] >= LLM_SESSION_LIMIT:
                st.warning(f"Session limit reached ({LLM_SESSION_LIMIT} questions per session).")
            elif now - st.session_state["llm_last_ts"] < LLM_COOLDOWN_SEC:
                st.warning("Please wait a couple of seconds before asking another question.")
            else:
                st.session_state["llm_ask_count"] += 1
                st.session_state["llm_last_ts"] = now
                system_prompt = build_ask_schema_prompt(ask_frames())
                try:
                    raw_gen = _call_openrouter(free.strip(), key, model_name, system_prompt)
                except urllib.error.HTTPError as e:
                    st.error(f"OpenRouter request failed (HTTP {e.code}).")
                    raw_gen = ""
                except urllib.error.URLError as e:
                    if isinstance(e.reason, TimeoutError) or "timed out" in str(e.reason).lower():
                        st.error("OpenRouter request timed out after 30 seconds.")
                    else:
                        st.error("OpenRouter network error: could not reach service.")
                    raw_gen = ""
                except TimeoutError:
                    st.error("OpenRouter request timed out after 30 seconds.")
                    raw_gen = ""
                except ValueError:
                    st.error("OpenRouter returned an empty response. Try rephrasing your question.")
                    raw_gen = ""
                except Exception:
                    st.error("OpenRouter request failed due to an unexpected error.")
                    raw_gen = ""

                if raw_gen:
                    ok, validated_sql, reason = validate_ask_sql(raw_gen)
                    st.code(validated_sql if ok else raw_gen, language="sql")
                    if not ok:
                        st.warning(f"Refused to run generated SQL: {reason}")
                    else:
                        try:
                            st.dataframe(run_ask_sql(validated_sql),
                                         width='stretch', hide_index=True)
                            st.caption(f"Model used: `{model_name}`")
                        except Exception as e:
                            st.error(f"Query failed: {e}")
