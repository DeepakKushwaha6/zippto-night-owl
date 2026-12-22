# STUDY_GUIDE.md — Zippto Night Owl

Study guide compiled strictly from `README.md`, `ANSWERS.md`, `WALKTHROUGH.md`, and `ASSUMPTIONS.md`.

---

## 1. The 12 Business Questions, Answers, and How Each Is Computed

Core definitions used across the questions:
- **Night:** `00:00` to before `04:00` IST (hours `0, 1, 2, 3`; hour `04:00` is day).
- **Since launch:** `created_at >= 2026-09-28 00:00:00 IST` (inclusive; week index 8 in Monday-based weeks starting `2026-08-03`).
- **Cleaned base:** delivered orders only (`status = 'DELIVERED'`), after removing byte-identical copies, repeated `order_id`s, test rows, `CANCELLED` rows, and `REFUNDED` event rows, with `legacy_pos` UTC timestamps shifted `+5:30` to IST and 13 city spellings mapped to 4 canonical cities.

| # | Question | Answer | How it is computed (`sql/05_answers.sql`) |
|---:|---|---|---|
| **Q1** | Delivered orders after cleaning (all 16 weeks) | **316,981** delivered orders | `COUNT(*)` over `orders_clean` across all 16 weeks (`2026-08-03` to `2026-11-23` IST). |
| **Q2** | Net GMV by city since launch (ranked) | 1. **Bengaluru:** ₹32,123,771.74<br>2. **Mumbai:** ₹29,164,027.49<br>3. **Gurugram:** ₹17,017,372.66<br>4. **Hyderabad:** ₹16,815,852.52 | `SUM(gmv) + SUM(refund_gmv)` on `agg_city_nd` where `since_launch`, grouped by canonical city and ordered descending. `refund_gmv` is negative and attributed to the base order's city. |
| **Q3** | Night share of orders since launch | **16.89%** (`29,343 / 173,726`) | `100.0 * SUM(n_orders) FILTER (WHERE is_night) / SUM(n_orders)` on `agg_nd` where `since_launch`. |
| **Q4** | AOV (GMV) of night vs day orders since launch | Night **INR 475.08** (`n=29,343`)<br>Day **INR 575.30** (`n=144,383`) | `AVG(gmv)` on `fact_orders` where `since_launch`, grouped by `is_night`. |
| **Q5** | On-time % (night vs day) since launch | Night **80.31%** (`23,566 / 29,343`)<br>Day **66.58%** (`96,136 / 144,383`) | `100.0 * SUM(on_time::INT) / COUNT(*)` where `on_time` is `delivered_minutes <= promised_minutes`, on `fact_orders` (`since_launch`), grouped by `is_night`. |
| **Q6** | Contribution margin per order (night vs day) since launch, incl. night store cost | Night **INR -21.52/order**<br>Day **INR 97.17/order** | Order margin = `22% × (GMV - discount) + delivery_fee - rider_cost (by IST hour) - INR 7 packaging`. Night subtracts the full fixed night store cost (`INR 2,060,800` = `16 stores × 56 nights × INR 2,300`, incl. empty nights) from night variable margin (`INR 1,429,287` → `INR -631,513`), divided by `29,343` night orders. Day has `0` store cost (`INR 14,030,314 / 144,383`). |
| **Q7** | City with most negative contribution margin per night order | **Hyderabad: INR -52.14/order** (worst)<br>Gurugram `-50.65`, Mumbai `-9.41`, Bengaluru `-1.77` | Per city (`since_launch AND is_night`): `(SUM(order_margin) - city_night_store_cost) / n_orders`, ordered ascending. Each city has 4 night-enabled stores × 56 nights × `INR 2,300` = `INR 515,200` store cost. |
| **Q8** | Night repeat rate since launch (`>= 2` night orders among night buyers) | **85.72%** (`7,687 / 8,968` customers) | Group `fact_orders` (`since_launch AND is_night`) by `customer_id`, count customers with `n_night_orders >= 2`, divide by all distinct customers with `>= 1` night order since launch. |
| **Q9** | Refund rate (refunded GMV as % of GMV) since launch | Night **2.719%** (`-378,998 / 13,940,154`)<br>Day **1.810%** (`-1,503,783 / 83,063,651`) | `100.0 * -SUM(refund_gmv) / SUM(gmv)` on `agg_nd` where `since_launch`, grouped by `is_night`. Refunds use the base order's `is_night` flag and city. |
| **Q10** | Duplicate order rows removed | **3,702** duplicate rows removed | Sum of step 1 (`1,133` byte-identical copies) + step 3 (`2,569` repeated `order_id`s after normalisation). Refunds deduplicated separately (`10,128` raw → `10,005` distinct = `123` refund duplicates removed). |
| **Q11** | Raw rows with timestamps in UTC | **102,224** raw rows | `COUNT(*)` on `raw_orders` where `source_system = 'legacy_pos'` (timestamps end in `Z`). |
| **Q12** | Experiment: night orders per assigned user & % lift (free delivery vs control) | `free_delivery`: **0.7467** (`15,754 / 21,098`)<br>`control`: **0.6501** (`13,589 / 20,902`)<br>Lift: **+14.85%** | Intention-to-treat (ITT): left-join `dim_experiment` (all `42,000` assigned users, including zero-order users) to `fact_orders` (`since_launch AND is_night`). Compute `n_night_orders / n_assigned` per arm and `% lift = (treatment - control) / control × 100`. |

---

## 2. Every Cleaning Decision in Plain Words (`sql/01`, `sql/02`, `ASSUMPTIONS.md`)

Raw inputs start at **340,249 rows** across three gzipped CSV parts, plus dimensions (`42,000` customers, `42,000` experiment assignments, `28` stores with `16` night-enabled, `240` riders) and cost tables.

1. **Load CSVs as text, then cast explicitly (`TRY_CAST`):** Mixed blanks and `Z` timestamps would otherwise coerce silently; explicit casting ensures `0` rows are silently dropped (`0` unparseable timestamps).
2. **Convert `legacy_pos` timestamps from UTC to IST (`+5:30`) first:** `102,224` rows from `legacy_pos` end in `Z` (UTC), while `app` rows are already IST. Converting before any filter prevents orders from landing in the wrong hour band, night/day bucket, or launch window.
3. **Standardise city names:** Trim whitespace, lowercase, and map 13 raw spellings (`BLR`, `bangalore`, `Bombay`, `Gurgaon`, `Hyd`, etc.) to 4 canonical cities (`Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`). `102,359` rows were canonicalised, leaving `0` mismatches against stores, riders, and customers.
4. **Remove exact byte-identical rows:** Drop `1,133` pure copy-paste duplicates (`340,249 -> 339,116`).
5. **Deduplicate repeated `order_id`s (Rule C):** After normalising city and timezone, keep the first row per `order_id`, removing `2,569` more rows (`339,116 -> 336,547`). All repeated IDs had identical business fields (GMV, fee, store, rider, customer). Normalising first and deduplicating on value then ID (Rule D) removes the exact same `3,702` total (`2,155 + 1,547`).
6. **Remove test rows:** Drop `900` distinct QA orders (`is_test = True`, `T`-prefixed IDs, customer `C_TEST_QA`, `GMV = 1`) so they cannot distort counts or revenue (`336,547 -> 335,647`).
7. **Exclude `CANCELLED` orders:** Remove `8,661` cancelled rows because the analysis base is delivered orders only (`335,647 -> 326,986`). All delivered rows have non-null `delivered_minutes`.
8. **Separate `REFUNDED` event rows from the order count:** Refund rows (`status = 'REFUNDED'`, negative GMV, `-R` ID suffix) are events, not separate orders. `10,128` raw refund rows deduplicate to `10,005` distinct IDs in `refunds_clean` and are removed from the delivered order table (`326,986 -> 316,981` delivered orders).
9. **Attribute refunds to the base order:** Strip `-R` and join to the base order (`0` orphans) so refund metrics (Q2, Q9) use the base order's city, timestamp, and night/day flag instead of the refund event's timestamp.
10. **Keep the truncated final day (`23 Nov 2026`):** Data ends at `05:03 IST` on `2026-11-23`; rows are kept so "all 16 weeks" stays intact, while weekly trend/backtest models use complete weeks `8–15` only.
11. **Build night store cost from a store × date calendar:** Use `generate_series` over all `16` night-enabled stores × `56` nights (`2026-09-28` through `2026-11-22`) = `896` store-nights (`INR 2,060,800`), never from orders—so zero-order store-nights are still charged.
12. **Apply fixed hourly rider and packaging costs:** Rider cost comes from `cost_rider_by_hour.csv` by IST hour (`₹58` for hours `0–3`, `₹42` for `4–5` and `22–23`, `₹34` otherwise); packaging is `₹7/order`. Store cost stays at aggregate level (never baked into single order rows).

**Row reconciliation:** `340,249 - 1,133 - 2,569 - 900 - 8,661 - 10,005 = 316,981`.

---

## 3. Worked Margin Example for One Order (`WALKTHROUGH.md`)

Example order from `fact_orders`: **`O0165437`**
- **City / Store:** Hyderabad, `SHYD02`
- **Timestamp:** `30 Sep 2026, 01:00 IST` (night band `00–04`)
- **GMV:** `₹461.16` | **Discount:** `₹0` | **Delivery fee:** `₹0` (free-delivery arm)

1. **Net revenue** = `22% × (GMV - discount) + delivery_fee`:
   `0.22 × (461.16 - 0) + 0 = ₹101.4552`
2. **Variable costs:**
   - Rider cost (hour `1` IST) = `₹58.00`
   - Packaging = `₹7.00`
3. **Variable order margin** (before fixed night store cost):
   `101.4552 - 58.00 - 7.00 = ₹36.4552`
4. **Fixed night store cost at city level:**
   - Hyderabad has `4` night-enabled stores × `56` nights = `224` store-nights × `₹2,300` = `₹5,15,200` (`515,200`).
   - Across `5,061` Hyderabad night orders since launch (sum of variable night margins `₹251,303.83`):
     `(251,303.83 - 515,200) / 5,061 = -₹52.14` per night order (Q7).
5. **Break-even math:**
   At the average pre-store night variable margin of `₹48.71/order`, one store-night needs `2,300 / 48.71 = 47.2` orders to break even; actual average volume is `29,343 / 896 = 32.7` orders per store-night.

---

## 4. How the Experiment Result Could Be Wrong (`WALKTHROUGH.md`, `ASSUMPTIONS.md`)

1. **Signup-date imbalance (`p = 0.009`, `~2.95 days`):** Treatment users signed up slightly earlier. If older user cohorts naturally order more at night, part of the observed lift is compositional—partially mitigated by CUPED, not fixable post hoc.
2. **No pre-launch night baseline:** Night delivery did not exist before `2026-09-28`, so pre-launch night orders are `0` for all `42,000` users. Pre-night balance checks and a night-orders DiD are undefined; CUPED must fall back to pre-launch total orders or margin.
3. **Novelty decay:** Weekly lift starts near `+37%` in week 8 and decays to `~0%` by week 15 (`treatment × week` interaction `-0.00337/week`, `p = 5.4e-14`). Using the 8-week average overstates steady-state demand.
4. **ITT dilution (by design):** Including all `42,000` assigned users (even non-orders) dilutes the effect on active night compliers, though ITT is the right estimand for the policy decision.
5. **Fixed store-cost allocation in per-user margin:** Allocating city fixed store cost per assigned user gives `-₹7.26` vs `-₹7.47` variable margin per user; incremental cost of an individual user is closer to variable margin.
6. **Refunded orders counted as non-conversions:** Because only delivered orders enter the base, a user whose sole night order was refunded counts as unconverted (level bias across both arms).
7. **No equilibrium repricing in pilot costs:** Delivery fees are counted as lost revenue and rider costs as observed; wider rollout could change rider supply or pricing.
8. **SRM and multiple testing:** Passing SRM (`21,098` vs `20,902`, `p = 0.34`) checks gross split balance, not subtle downstream selection, and `~11` outcome tests are reported at the 5% two-sided threshold without multiple-comparison correction.

---

## 5. Role of Each Folder and Key Files (`README.md`, `WALKTHROUGH.md`)

- **`data/`**: Supplied raw inputs (`orders_part{1,2,3}.csv.gz`, `customers.csv.gz`, `experiment_assignment.csv.gz`, `stores.csv`, `riders.csv`, `cost_sheet.json`, `cost_rider_by_hour.csv`, `questions.md`, `README.md`).
- **`sql/`**: Ordered DuckDB SQL pipeline (`01_raw_views.sql` → `08_exports.sql`) covering typed raw views, cleaning & DQ tables, order economics & store-night calendar, aggregates/waterfalls, the 12 answer queries (`Q1`–`Q12`), experiment panels, bonus/ask queries, and parquet/CSV exports.
- **`src/`**: Python orchestration and verification modules (`db.py`, `build_answers.py`, `exp_stats.py`, `verify_pandas.py`, `bonus.py`, `charts.py`, `build_md.py`, `build_report.py`, `dash.py`).
- **`tests/`**: 31 `pytest` checks covering row-count reconciliation, uniqueness, 4 canonical cities, store-night calendar, margin formulas, live SQL vs `ANSWERS.md`/`PDF`, and dashboard filter rules (including empty selections).
- **`outputs/`**: Generated artifacts (`zippto.duckdb`, parquet files for the dashboard, CSV exports, `answers.json`, `experiment_results.json`, `verification.json`, `bonus.json`).
- **`report/`**: `Zippto_Report.pdf` (page 1 CFO memo + M1–M4, M7, bonus) and generated charts in `report/figs/`.
- **Root files:** `run_all.py` (single command rebuilding everything + running tests), `app.py` (5-tab Streamlit dashboard), `requirements.txt` (pinned dependencies), and documentation (`README.md`, `ANSWERS.md`, `WALKTHROUGH.md`, `ASSUMPTIONS.md`, `AI_LOG.md`, `SUBMISSION.md`).

---

## 6. 25 Practice Interview Questions (Without Answers)

1. Why is "night" defined as `00:00` to before `04:00` IST instead of including hour `04:00`?
2. Which raw rows are in UTC, how do you identify them, and what happens to Q3–Q7 and Q12 if you filter by launch date before converting to IST?
3. Why does the pipeline read the raw order CSVs as strings and `TRY_CAST` columns rather than letting DuckDB auto-detect column types?
4. What is the difference between the `1,133` byte-identical duplicate rows and the `2,569` repeated `order_id` rows?
5. How do deduplication Rule C (byte-first) and Rule D (normalise-first) differ, and why do both leave business totals unchanged?
6. Why are `10,005` `REFUNDED` rows removed from `orders_clean` even though they correspond to real delivered orders?
7. How are refunds attributed to cities and night/day bands in Q2 and Q9, and why is the refund row's own timestamp ignored?
8. Why does the store-night calendar produce `896` store-nights (`INR 2,060,800`), and why must it be built with `generate_series` instead of from delivered orders?
9. Write out the full per-order variable margin formula and explain what happens to fixed store cost at the order vs aggregate level.
10. Night orders have higher on-time delivery (`80.31%` vs `66.58%`), yet lose `INR 21.52` per order—what are the two financial drivers of that loss?
11. How is the break-even volume of `47.2` orders per store-night derived, and how does it compare with actual night volume?
12. Why is Hyderabad the worst-performing city at night (`-INR 52.14/order`) while Bengaluru is near break-even (`-INR 1.77/order`)?
13. Why is `23 Nov 2026` kept in the dataset despite ending at `05:03 IST`, and why is week `16` excluded from the weekly novelty trend and forecast?
14. In Q12, why is the denominator `21,098` vs `20,902` assigned users rather than only users who placed an order?
15. What does the SRM check (`p = 0.34`) test, and why does passing SRM not rule out all threats to the experiment?
16. Why is the signup-date baseline imbalance (`p = 0.009`, `~2.95 days`) a concern even when city balance passes?
17. Why were pre-launch night orders unusable as a CUPED covariate or DiD baseline, and what covariates were used instead?
18. Why should AOV be evaluated with user-clustered standard errors when analysed at the order level?
19. How does the novelty test (`treatment × week` interaction `-0.00337/week`, `p = 5.4e-14`) change how leadership should read the `+14.85%` headline lift?
20. Free delivery lifts night orders per user (`+14.85%`) while cutting margin per user (`-INR 7.47`)—does the lift cannibalise day orders?
21. Why does the spillover matching analysis (`-0.05` day orders, `p = 0.14`) require sorting by `customer_id` before a seeded shuffle, and why is it non-causal?
22. How did the 4-week OLS trend forecast perform against a naive last-value baseline in the held-out backtest (`weeks 14–15`)?
23. Under the dashboard's filter rules, what should happen when a user selects an empty list `[]` vs `None`, and how is night store cost handled when filtering to a single experiment group?
24. Why must the dashboard week selector take the union of weeks with orders and weeks with night store cost?
25. How does the repository ensure that no number in `ANSWERS.md`, the PDF report, or the dashboard is hand-typed or out of sync with SQL?
