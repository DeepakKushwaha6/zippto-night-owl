# WALKTHROUGH.md — how this project works, end to end

Companion to `README.md`. It covers: (1) every cleaning decision,
(2) one hand-worked margin example, (3) every statistical test and why it was
chosen, (4) how the experiment could be wrong, (5) the role of every file, and
(6) 25 Q&A. All numbers below come from `outputs/` and are reproduced by
`python run_all.py --with-tests`.

---

## 1. Cleaning decisions (in execution order; `sql/01`, `sql/02`)

Raw inputs: three order CSV parts (**340,249 rows**), customers (42,000),
experiment assignment (42,000), 28 stores (16 night-enabled), 240 riders,
`cost_sheet.json`, `cost_rider_by_hour.csv`.

| # | Decision | Why | Effect on rows / numbers |
|---|---|---|---|
| 1 | Read all three CSV parts as strings, then `TRY_CAST` every column | the files mix types (GMV has blanks, timestamps end in `Z`); casting at read time fails loudly on bad rows instead of silently coercing | 0 rows lost to casts |
| 2 | **`legacy_pos` timestamps are UTC → +5:30 before any filter** | they end in `Z`; without conversion ~102,224 rows land in the wrong hour band, wrong night/day, wrong launch window | 0 rows, 102,224 rows re-timestamped (exported as `dq_normalisation.utc_rows`) |
| 3 | City: trim + lowercase + map 13 raw spellings to 4 canonical cities | raw spellings (`BLR`, `bangalore`, `Bombay`, `Hyd`, …) would split Q2/Q7 | 0 rows; 102,359 rows had a non-canonical spelling (`city_rows_canonicalised`); 0 mismatches against stores/riders/customers after mapping |
| 4 | Drop **byte-identical duplicate rows** (all columns equal on raw strings) | 1,133 pure repeats carry no information | −1,133 |
| 5 | **De-duplicate on `order_id` keeping the first row** (rule C) | 2,569 order_ids repeat with *identical business content* after step 2–3 (verified: 0 differing values in order content across duplicates) | −2,569. Alternative rules (D: normalise first then value-dedupe) remove the same 3,702 total — see `dq_dedup_rules.csv`; both routes are shown in M1 |
| 6 | Remove **test rows** (`is_test`, `T…` prefix, `C_TEST_QA` customer, GMV = 1) | QA artifacts, not business orders | −900 |
| 7 | Remove **CANCELLED** rows | analysis base is delivered orders (`questions.md`: "delivered only after cleaning") | −8,661 |
| 8 | Remove the **10,005 `REFUNDED` event rows** (they duplicate a delivered base order with the same id) | a refund event is not an order; its money lives in `refunds_clean` (10,128 raw rows → 10,005 distinct ids after dropping 123 duplicate event rows) | −10,005 → **Q1 = 316,981 delivered orders** |
| 9 | Refunds joined to the base order's city/hour for Q2/Q9 | refunds carry their own timestamps; attribution must follow the order | no row change; Q9 = −refund GMV ÷ GMV |
| 10 | Night = hour ∈ {0,1,2,3} IST; since launch = `created_at ≥ 2026-09-28 00:00 IST` | fixed by `questions.md` / cost sheet | defines every night figure |
| 11 | Store cost from a **store × night calendar** (16 stores × 56 nights = 896 store-nights, ₹2,300 each = ₹20,60,800), never derived from orders | empty store-nights must still be charged; deriving cost from orders would make quiet nights free | night margin/order = (variable − cost) ÷ night orders |
| 12 | Rider cost by **IST hour** from `cost_rider_by_hour.csv`; packaging ₹7/order | fixed definitions | part of every order margin |

Every step writes `outputs/dq_steps.csv` (before = previous after) and
`dq_checks` (14 invariants: unique order_id, no test rows, 4 cities, city
consistency, store-nights = stores × nights, no night orders at non-enabled
stores, no orders before signup, no orphan refunds, discount ≤ GMV, GMV ≥ 0,
no null delivered_minutes, no unparseable timestamps, …). `run_all.py` aborts
if any check fails.

**Row reconciliation:** 340,249 − 1,133 − 2,569 − 900 − 8,661 − 10,005 = **316,981**.

---

## 2. One hand-worked margin example

Take a real row from `outputs/zippto.duckdb` (reproduce with the SQL below):

```sql
SELECT order_id, city, store_id, order_date,
       EXTRACT(hour FROM created_at_ist) AS h, gmv, discount, delivery_fee,
       net_revenue, rider_cost, packaging, order_margin
FROM fact_orders
WHERE order_id = 'O0165437';
```

| Field | Value |
|---|---|
| order | `O0165437`, Hyderabad, store `SHYD02`, created **30 Sep 2026, 01:00 IST** (night) |
| GMV | ₹461.16, discount ₹0, delivery fee ₹0 (free-delivery arm) |

**Step 1 — net revenue** (cost sheet: 22% of GMV minus discount, plus fee):

```
net revenue = 0.22 × (461.16 − 0) + 0 = ₹101.4552
```

**Step 2 — variable costs:**

```
rider cost (hour 1 IST from cost_rider_by_hour.csv) = ₹58.00
packaging                                          = ₹ 7.00
```

**Step 3 — order margin:**

```
order margin = 101.4552 − 58 − 7 = ₹36.4552
```

(That is the *variable* margin — before store cost. Day orders of the same size
also carry a delivery fee, which is why day margins average +₹97.17.)

**Step 4 — the fixed night store cost, at city level:**

```
SHYD02 on the night of 30 Sep is one of 16 stores × 56 nights = 896 store-nights
cost of that store-night                          = ₹2,300
Hyderabad nights cost (16 stores × 56 nights × ₹2,300) = ₹5,15,200
Hyderabad night orders since launch               = 5,061
```

City night margin/order (Q7):

```
(Σ Hyderabad night order margins − 515,200) ÷ 5,061 = (251,303.83 − 515,200) ÷ 5,061 = −₹52.14
```

All four cities share the same ₹515,200 (identical store counts), so the ranking
is driven purely by night order volume and margin per order: Bengaluru −₹1.77
(10,070 orders), Mumbai −₹9.41 (8,973), Gurugram −₹50.65 (5,239), Hyderabad
−₹52.14 (5,061).

**Break-even:** a store-night needs `2,300 ÷ 48.71 = 47.2` orders at the average
pre-store night margin of ₹48.71. The average store-night delivers
`29,343 ÷ 896 = 32.7` orders — below break-even (report page 1 and M2).

---

## 3. Every statistical test and why (`src/exp_stats.py`, `src/bonus.py`)

| # | Test | Where | Why this test |
|---|---|---|---|
| 1 | **Two-sided binomial test** of treatment share vs 0.5 | SRM check (21,098 vs 20,902, p = 0.34) | SRM is a count-level property of randomisation; binomial is the exact test for "did a fair coin produce this split?" — no approximation at n ≈ 42k |
| 2 | **χ² test of independence** (group × city) | baseline balance | categorical composition; χ² asks whether treatment assignment is associated with city |
| 3 | **Welch two-sample t-test + Cohen's SMD** | pre-launch orders, pre-GMV, pre-AOV, signup date | Welch does not assume equal variances; SMD gives a scale-free effect size so "2.95 days on signup date" can be judged next to "0.02 orders" |
| 4 | **Two-proportion z-test (pooled)** | night conversion (binary per user) | large n, binary outcome; pooled SE is the standard test for a difference of proportions |
| 5 | **Welch t-test + seeded bootstrap (2,000 reps, seed fixed)** | night orders/user, margin/user, fees/user, AOV | counts and money are right-skewed; the bootstrap CI/p does not assume normality, the Welch result is reported alongside as a cross-check |
| 6 | **User-clustered (robust) SE on per-order AOV** | AOV per order | orders nest inside users → per-order rows are not independent; clustering fixes the SE (the point estimate is unchanged) |
| 7 | **CUPED**: OLS of the post outcome on treatment + pre-launch covariate | night orders/user, margin/user | subtracts variance explained by the pre-period and adjusts for chance imbalance; covariate = pre-launch *total* orders / margin because pre-launch *night* activity is identically zero |
| 8 | **Difference-in-differences** (user panel, treatment × period) | total orders, day orders, margin | differences out time trends common to both arms; night DiD is reported as N/A (no pre-launch night baseline exists) |
| 9 | **Weekly lift z-tests + panel OLS with `treatment × week` interaction, cluster-robust SE** | novelty test | the interaction *is* the decay trend: −0.00337/week (p = 5.4e-14) says the lift fades rather than persisting |
| 10 | **Out-of-sample backtest**: OLS trend on weeks 8–13, predict 14–15, WMAPE vs naive last-value, classical 95% prediction intervals | 4-week forecast (bonus) | a forecast is only credible if it beats naive on held-out weeks — it does not (4.2% vs 2.8%), and the report says so |
| 11 | **Matched difference-in-differences on change** (greedy 1:1 match on pre-launch day orders within city, both sides sorted then seed-shuffled) | spillover bonus (a) | observational only: matching controls for tenure/activity; result −0.05 (p = 0.14) is reported with an explicit *no causal claim* |

Why not more? With one pre-period and no randomised night access, anything
fancier (synthetic control, RD) would add assumptions the data cannot check.
`questions.md` asked for ITT, CUPED/DiD, shift check, novelty and failure modes
— each has exactly one test above.

---

## 4. How the experiment could be wrong (failure modes, also in report M4)

1. **Signup-date imbalance (p = 0.009, 2.95 days).** Treatment users signed up
   slightly earlier; if cohort age drives night ordering, part of the effect is
   compositional. Mitigations used: CUPED with pre-launch volume/margin, SMD
   reporting, city χ². Residual risk: real, flagged, not fixable post hoc.
2. **No pre-launch night baseline.** Night delivery did not exist before
   28 Sep (pre-launch night orders are identically zero for all 42,000 users),
   so night outcomes cannot be DiD-ed and pre-night balance cannot be checked.
   We fall back to total/day pre-period covariates — a weaker control.
3. **Novelty decay.** Lift starts at ~+37% and reaches ~0 by week 15
   (trend p = 5.4e-14). An 8-week average therefore **overstates** the steady
   state; any business case built on the average lift is wrong.
4. **ITT dilution (by design).** Non-responders stay in their arm; ITT
   understates the effect on *compliers* but is the unbiased number for the
   policy decision. We report ITT only, per `questions.md`.
5. **Margin/user includes an average allocation of fixed store cost**
   (−₹7.26 vs −₹7.47 variable). Store cost is city-level and would not vanish
   if one user churns; the incremental margin of the experiment is closer to the
   variable number. Both are shown.
6. **Refunded orders count as non-conversions.** The analysis base is delivered
   orders; a user whose only night order was refunded counts as unconverted.
   Defensible (revenue never realised) but it biases conversion *down* slightly
   for both arms equally — a level effect, not a treatment effect.
7. **Fees are counted as lost revenue, rider costs as observed.** If merchants
   or riders reprice in response to the experiment (beyond the pilot), the
   margin effect would drift; the pilot window is short (8 weeks).
8. **SRM is clean (p = 0.34) but not proof of no selection** — only gross
   count imbalance is tested. Fine-grained selection (e.g. heavy night users
   opting in) cannot happen because assignment was imposed, not chosen.

---

## 5. Every file's role

```
zippto-night-owl/
├── run_all.py                 # ONE command: 8 steps (SQL → stats → verify →
│                              #   bonus → charts+ANSWERS → report → tests)
├── requirements.txt           # pinned versions (Python 3.13)
├── data/
│   ├── orders_part{1,2,3}.csv.gz   # 340,249 raw order rows (gzip)
│   ├── customers.csv.gz            # 42,000 users
│   ├── experiment_assignment.csv.gz # free_delivery / control per user
│   ├── stores.csv                  # 28 stores, 16 night-enabled
│   ├── riders.csv                  # 240 riders
│   ├── cost_sheet.json             # 22%, ₹7, ₹2,300/night (the cost authority)
│   ├── cost_rider_by_hour.csv      # rider cost by IST hour
│   ├── questions.md                # THE authority on the 12 questions
│   └── README.md                   # what each input is
├── sql/
│   ├── 01_raw_views.sql       # typed raw views over the gz CSVs + dimensions
│   ├── 02_clean.sql           # normalise → dedup → test/cancelled/refund steps,
│   │                          #   dq_steps, dq_checks, dq_dedup_rules, dq_normalisation
│   ├── 03_economics.sql       # fact_orders (margins), dim_store_nights,
│   │                          #   night_store_cost + totals (ALL/CITY/CITY_WEEK/WEEK)
│   ├── 04_metrics.sql         # waterfall, city/band/hour aggregates, weekly panels
│   ├── 05_answers.sql         # the 12 answers, each marked "-- Qn BEGIN/END"
│   ├── 06_experiment.sql      # assignment, user-level outcomes, exp_user_week panel
│   ├── 07_bonus.sql           # spillover inputs, forecast weeks, 14 canned
│   │                          #   parameterised ask_questions (read-only SELECT)
│   └── 08_exports.sql         # parquet/CSV/JSON exports the app and docs read
├── src/
│   ├── db.py                  # runs sql files, extracts the stored answer queries
│   ├── build_answers.py       # answers.json + denominators/definitions text
│   ├── exp_stats.py           # all experiment tests (§3 rows 1–9) → experiment_results.json
│   ├── verify_pandas.py       # re-computes all 12 answers from the raw CSVs in
│   │                          #   pure pandas → verification.json (31 checks)
│   ├── bonus.py               # spillover matching + forecast/backtest → bonus.json
│   ├── charts.py              # 5 report figures → report/figs/
│   ├── build_md.py            # ANSWERS.md from answers.json
│   ├── build_report.py        # report/Zippto_Report.pdf (memo page + M1–M4/M7/bonus)
│   └── dash.py                # data layer: filter functions + store-cost rules
├── app.py                     # Streamlit: Overview / Experiment / Data quality /
│                              #   12 answers / Ask the data (optional LLM via secrets)
├── tests/                     # 31 pytest checks (reconciliation, formulas,
│                              #   stored queries, PDF numbers, dashboard rules)
├── outputs/                   # ALL generated results (duckdb, parquet, CSV, JSON)
├── report/Zippto_Report.pdf   # the report (page 1 = CFO memo)
├── ANSWERS.md                 # generated: 12 answers × (query, definition, denominator)
├── ASSUMPTIONS.md             # every ambiguous choice + effect on numbers
├── AI_LOG.md                  # real mistakes + owner-check table
├── WALKTHROUGH.md             # this file
└── SUBMISSION.md              # links + 3-line summary
```

Python never computes an answer from data except `exp_stats`, `bonus` and
`verify_pandas` — all of which read SQL outputs or raw CSVs and are cross-checked
against SQL. Charts, docs and the PDF only format `outputs/`.

---

## 6. 25 Q&A

**Q1. Why is "night" 00:00 to before 04:00 IST?**
`questions.md` fixes it, and it matches the cost sheet's store-cost window
(00:00–04:00). Hour 04:00 is day.

**Q2. Why convert `legacy_pos` timestamps before anything else?**
They are UTC (end in `Z`). 102,224 rows would otherwise fall into wrong hours,
wrong night/day bands and a wrong launch window. Conversion happens in step 2
of cleaning, before any filter.

**Q3. Why drop byte-identical rows before de-duplicating on order_id?**
It separates two phenomena: 1,133 pure copy-paste repeats vs 2,569 ids that
repeat with identical *business* content. Both are removed (3,702 total), and
showing both rules (C and D in `dq_dedup_rules.csv`) proves the total is
order-independent.

**Q4. Why is Q10 = 3,702 and not 1,133?**
Because both dedup routes — byte-first (1,133 + 2,569) and normalise-first
(2,155 + 1,547) — remove exactly 3,702 rows. The answer reports both splits.

**Q5. Why exclude cancelled and test orders?**
`questions.md` requires delivered orders after cleaning; test rows are QA
artifacts (GMV = 1, `C_TEST_QA`).

**Q6. Why do refunds have their own rows and timestamps?**
The source models a refund as an event row sharing the order_id. We drop those
event rows from the order base (they are not orders) and keep a separate
`refunds_clean` table (10,128 → 10,005 distinct) linked to the base order for
city attribution (Q2, Q9).

**Q7. What exactly is net revenue?**
`22% × (GMV − discount) + delivery_fee` (cost sheet). Margin = net revenue −
rider cost (by IST hour) − ₹7 packaging.

**Q8. Night AOV is lower and on-time is better — why does night still lose money?**
Because night orders carry no delivery fees in the pilot (free delivery) and,
after variable margin (+₹48.71 avg), the **fixed** ₹2,300/store-night swamps
it: 29,343 night orders generate ₹14.29L variable margin against ₹20.61L cost.

**Q9. Where does the break-even 47.2 come from?**
₹2,300 ÷ ₹48.71 average pre-store margin per night order = 47.2 orders per
store-night. Average actual = 29,343 ÷ 896 = 32.7.

**Q10. Why is break-even per store-night and not "₹20.61L ÷ total margin"?**
Because the cost is incurred per store-night; the pool-level division answers a
different question. (The first draft of the memo made exactly this error — see
AI_LOG mistake 9 — and the number 43,063.4 was replaced by 47.2.)

**Q11. Which city is worst and why?**
Hyderabad: −₹52.14 per night order (₹5.15L cost ÷ 5,061 orders with the same
₹48.71-class margins as elsewhere). Night order volume — not margin rate —
drives the city ranking.

**Q12. Why build store cost from a calendar instead of from orders?**
Empty store-nights still cost money. Deriving cost from orders would make quiet
nights free and bias every city/hour comparison.

**Q13. Why 896 store-nights?**
16 night-enabled stores × 56 nights (28 Sep – 22 Nov). The test
`store_nights = stores × nights` asserts exactly this.

**Q14. What does ITT mean here?**
Every one of the 42,000 assigned users is analysed in the arm they were
assigned to, whether or not they ever opened the app at night. ITT is the
unbiased estimate of the *policy* effect.

**Q15. Why check SRM?**
A 50/50 split that comes out 21,098/20,902 (p = 0.34) shows assignment was not
distorted downstream. SRM is the first thing that invalidates an experiment.

**Q16. Why is the signup-date imbalance (p = 0.009) a real risk?**
It is the one baseline check that fails: treatment users are ~3 days older in
tenure. If tenure drives night ordering, part of the effect is compositional.
CUPED and the pre-volume balance checks reduce but cannot eliminate this.

**Q17. Why CUPED on pre-launch total orders instead of pre-launch night orders?**
Pre-launch night orders are identically zero for all 42,000 users (the product
did not exist) — zero variance means the covariate is undefined. This is recorded
as a failure mode, not hidden.

**Q18. Why cluster AOV by user?**
AOV is per-order, but orders repeat within users; treating them as independent
understates the standard error. The clustered version (+₹0.44, p = 0.74) is the
honest one.

**Q19. What does the novelty test actually say?**
Weekly lift decays from ~+37% (week 8) to ~0 (week 15); the
`treatment × week` interaction is −0.00337/week (p = 5.4e-14). The free-delivery
effect is a launch spike, not a level shift.

**Q20. Why no causal claim on the spillover bonus?**
Users chose to order at night (observational). We match on pre-launch day
orders within city and difference the change, but unmeasured differences can
remain — hence "no evidence of a shift", not "the effect is zero".

**Q21. Why does the naive forecast beat the OLS trend model?**
Backtest WMAPE: model 4.2% vs naive-last-value 2.8% (weeks 14–15 held out). With
8 smooth declining weeks, carrying the last value forward is hard to beat; the
report recommends treating the trend forecast as a range, not a plan.

**Q22. How does the dashboard allocate night store cost under filters?**
Cost appears only when the 00–04 band is in scope, is scoped to the selected
cities × weeks (week options = union of weeks with orders and weeks with cost,
so the 23 Nov night is never dropped), and is **not** split across experiment
groups: selecting a single group shows margins before store cost with an
explicit "not allocated" note. Empty selection ⇒ 0, never a silent "all".

**Q23. Why does an empty filter show zeros instead of everything?**
`None` means "no filter" (all) for programmatic use; `[]` is an explicit empty
selection and must return an empty result. The UI pre-selects all values;
tests cover both semantics.

**Q24. How do I know no number was typed by hand?**
Every figure in `ANSWERS.md`, the PDF, the memo and the dashboard is generated
from `outputs/` by `build_md.py`, `build_report.py` and `app.py`; the one
hand-typed number that slipped into the report (M1 normalisation) was caught by
review, replaced by a computed export, and AI_LOG records it. `verify_pandas.py`
re-derives all 12 answers from the raw CSVs independently (31/31 match), and the
tests re-run the stored SQL and grep the PDF for the same numbers.

**Q25. What is the fastest way to re-check everything?**
`python run_all.py --with-tests` — full rebuild from the gz CSVs, 14 DQ checks,
31 verification checks, 31 pytest tests, fresh PDF. Then open
`report/Zippto_Report.pdf` page 1 and `ANSWERS.md`.
