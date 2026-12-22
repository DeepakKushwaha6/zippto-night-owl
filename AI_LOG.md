# AI_LOG.md - what I did, how it was checked, and every real mistake

Working log for "Zippto Night Owl". Mistakes below actually happened during
this build - none are invented. The M7 section of the report quotes this file.

## How the work was checked (throughout)

- Every cleaning step writes a row-count reconciliation (`outputs/dq_steps.csv`);
  each step's "before" must equal the previous step's "after".
- 14 automated DQ checks (`dq_checks` table): unique order_id, no test rows,
  exactly 4 cities, city matches store/rider/customer, no unassigned customers,
  no null delivered_minutes, store-nights = stores x nights, no night orders at
  non-enabled stores, no orders before signup, no orphan refunds, no
  discount > GMV, no negative GMV, no unparseable timestamps.
- **All 12 answers re-computed a second time in pandas from the raw CSVs**
  (`src/verify_pandas.py`, 31 field-level checks) and must match DuckDB exactly;
  `run_all.py` fails if they do not.
- `tests/` re-asserts reconciliation, uniqueness, store-night count, margin
  totals at order/city/hour/week level, dashboard filter behaviour (including
  empty selections), and that ANSWERS.md and the PDF contain the same numbers.

## Timeline

### 1. Profiling (before writing the pipeline)
Read all inputs. Verified each known trap: 340,249 raw rows; 102,224 UTC rows
(all legacy_pos, all end in Z); 13 city spellings; 917 test rows (900 ids,
T-prefixed, C_TEST_QA, GMV 1); 10,128 refund rows (10,005 distinct ids, all
base orders DELIVERED, 0 orphans); 1,133 byte-identical duplicate rows;
3,579 non-refund order_ids repeat; 0 delivered rows with null delivered_minutes;
0 night orders at non-night-enabled stores; 0 orders before signup; 0 city
mismatches after canonical mapping. Also found: **pre-launch night orders are
identically zero for all 42,000 users** (night delivery did not exist before
launch) - this changed the experiment design (see mistake 3).

### 2. Pipeline (sql/01..08, run_all.py)
Built cleaning -> economics -> metrics -> answers -> experiment -> bonus ->
dashboard exports. Row reconciliation: 340,249 -1,133 -2,569 -900 -8,661
= 316,981 delivered orders + 10,005 refund rows.

### 3. Statistics, verification, dashboard, report, tests
See mistakes below; final state: 31/31 verification checks match, all tests
pass, report rendered page-by-page and layout fixed.

## Real mistakes made and fixed

### Mistake 1: duplicate-count label mismatch between the two methods
The pandas verifier called rows "exact duplicates" **after** normalising city
and timestamps (2,155 rows), while SQL counted **byte-identical** rows first
(1,133). Both totals removed were identical (3,702) and every answer except the
Q10 breakdown matched - the test failure on `exact_duplicate_rows` is what
caught it. Fixed by counting byte-identical copies on the raw strings in pandas
and adding rule D to `dq_dedup_rules` so both routes are visible in M1.
**Effect on numbers: none on Q1-Q9, Q11, Q12; Q10's split is now labelled
honestly under both rules.**

### Mistake 2: matched-sample bias in the spillover bonus
The first greedy matcher broke ties in integer pre-launch day orders by row
index - which is customer_id order, i.e. tenure - so matched controls were
systematically long-tenured, more active users. Result: a spurious
"-0.98 day orders, p = 1e-166" that contradicted the raw means (night users
3.44 vs non-night 3.44 post-launch). Fixed by shuffling both sides with a
fixed seed before matching - but then a second run gave a different answer
(-0.02 vs -0.06) because DuckDB's join output row order changes between runs
and a seeded shuffle of a differently-ordered frame picks different pairs.
Fixed properly by sorting both sides by customer_id before the seeded shuffle
(and ORDER BY in the parquet export). Final deterministic result: -0.053
(95% CI about [-0.12, +0.02], p = 0.14) - no evidence of a day-order shift.
**Effect on numbers: the bonus (a) conclusion changed from "significant
cannibalisation" to "no significant difference"; the exact matched estimate
stabilised at -0.05 (p = 0.14).**

### Mistake 3: impossible CUPED covariate
First CUPED implementation used pre-launch **night** orders as the covariate -
identically zero for every user, so variance = 0 and the adjustment was
undefined (numpy warned, then crashed on a boolean-index bug). Fixed twice over:
covariate switched to pre-launch total orders (night metric) and pre-launch
margin (margin metric), and the index dtype bug fixed. Also removed the
pre-night balance test and the night-orders DiD with an explicit "not
applicable" note instead of silently reporting zeros.
**Effect on numbers: CUPED results are valid; pre-night balance/DiD are
correctly reported as undefined.**

### Mistake 4: weekly denominators dropped zero-order users
The first `exp_weekly_group` query left-joined orders onto assigned users, so a
user with no orders in a week disappeared from that week's denominator -
inflating per-user rates. Caught in code review before any number was
published; rebuilt as `assigned groups x weeks` cross join with COALESCE.
**Effect on numbers: none - the broken version never produced an answer.**

### Mistake 5: Q10 refund-duplicate column counted ids, not rows
The first version counted "refund ids that appear twice" (123 ids / 246 rows
involved) under a column named `refund_dup_rows_removed`. Fixed to
`raw refund rows - distinct refund ids` = 123 rows actually removed, and later
restructured so the answer carries raw/distinct refund counts explicitly.
**Effect on numbers: Q10 breakdown only; total unchanged.**

### Mistake 6: `dq_dedup_rules` rule A had rows_removed = 0
Copy-paste bug: rule A subtracted `stg_s1` from itself. Rewrote the whole
rules table with computed notes (string concatenation of live counts) so no
count can be typed by hand again.
**Effect on numbers: M1 rules table only.**

### Mistake 7 (minor, loud): DuckDB binding errors during build
- compared VARCHAR gmv to a number without casting;
- `COUNT(DISTINCT *)` is invalid - used `SELECT DISTINCT`;
- ambiguous `city` column in a join (order city vs store city);
- waterfall `CASE WHEN is_night` outside the GROUP BY;
- `read_csv(..., format='json')` is not a parameter - used `read_json_auto`;
- `dim_rider_cost` column named `hour` while the join expected `hour_ist`.
Each failed immediately with a binder error before any answer existed; fixed
one by one. Listed because they are part of the honest record, not because
they changed results.

### Mistake 8: week-index misalignment between orders and store costs
`fact_orders.week_index` anchors weeks on Monday (date - weekday offset),
but `dim_store_nights.week_index` divided the raw date by 7 with a rounding
cast, so the week boundary fell mid-week: nights of 20-22 Nov were charged to
week 16 while the orders placed those nights sat in week 15. Effect: any
week-filtered view (including the dashboard's default all-weeks filter, whose
options came from orders only) under-allocated the fixed night store cost -
INR 147,200 short in total, and the Hyderabad night margin read -46.69
instead of -53.96. Caught while reconciling a dashboard number against Q7.
Fixed by using the identical Monday-anchored expression in both tables and by
taking the week filter options as the UNION of weeks with orders and weeks
with cost (23 Nov has cost but zero delivered orders - all 23 rows that day
are refunds). Totals were always right (ALL/CITY scopes never filtered weeks),
so no published answer changed - only week-scoped views.
**Effect on numbers: dashboard week-filtered margins; Q1-Q12 unchanged.**

### Mistake 9: report content and layout bugs found by opening the pages
Rendering the PDF and looking at every page caught: reportlab table cells do
not wrap raw strings (M1/M2 tables overlapped) -> all cells now go through a
Paragraph; a hand-typed "129,936" in the M1 issues table -> replaced with the
computed dq_normalisation export (102,359); the memo's break-even divided the
whole cost pool by average margin and labelled the result "per store-night"
(43,063.4) -> recomputed per store-night (2,300 / 48.71 = 47.2) in both the
memo and the M2 sensitivity table; raw markdown (** and |---|) leaked into M3
cells -> stripped; the Q7 night-variable-margin column was empty because
build_answers did not export order_margin -> exported; the memo said the
forecast model "only matches the naive baseline" while its WMAPE (4.2%) is
worse than naive (2.8%) -> reworded to "does not beat".
**Effect on numbers: break-even 47.2 (correct), M1 normalisation 102,359
(computed), no other number changed; layout only.**

### Mistake 10: two test failures from wrong assumptions about interfaces
The answers test tried to execute the stored `CREATE OR REPLACE TABLE ...
AS SELECT` on a read-only connection (now strips to the SELECT part), and
the PDF test used a pypdfium2 method that does not exist (`page.get_text`;
the API is `page.get_textpage().get_text_range()`). Both were bugs in the
tests, not in the pipeline; fixed and all 31 tests pass.
**Effect on numbers: none.**

## Marked section for the owner's own checks

> **Owner:** record anything you re-ran yourself (tool, query, number you got,
> whether it matched the pipeline). Nothing here has been written by the AI.
>
> | # | what you checked | your number | pipeline number | match? |
> |---|------------------|-------------|-----------------|--------|
> | 1 |  |  |  |  |
> | 2 |  |  |  |  |
> | 3 |  |  |  |  |

## Found in a later AI review
- The night store-cost calendar ended at the latest raw timestamp (a refund on 23 Nov), giving 57 nights instead of 56. Fixed to end at the last delivered order; night margin per order moved from -22.78 to -21.52.
- README and SUBMISSION called the +14.85% lift "night conversion". It is night orders per user; night conversion was not significant (p = 0.38).

## Verification run (2026-12-22)

Clean clone check run on `2026-12-22` (IST) inside a Python 3.13.13 virtual environment (`.venv`) with `pip install -r requirements.txt` and `python run_all.py --with-tests`:

```text
=== 1/8  DuckDB pipeline (sql/01..08) ===
fact_orders rows            : 316,981
store-nights (stores x nights): 896
dq_checks passed            : 15

=== 4/8  independent pandas recomputation (src/verify_pandas.py) ===
verification: 31 checks, 0 failed

=== 6/8  charts + ANSWERS.md (src/charts.py, src/build_md.py) ===
ANSWERS.md written (194 lines)

=== 7/8  PDF report (report/Zippto_Report.pdf) ===
report/Zippto_Report.pdf written

=== 8/8  dashboard data check (outputs/*.parquet) ===
  agg_dashboard.parquet                 178.4 KB
  ask_questions.parquet                   2.7 KB
  bonus_weekly_night_city.parquet         2.0 KB
  exp_user_level.parquet               1738.0 KB
  exp_user_week.parquet                1974.7 KB
  exp_weekly_group.parquet                2.4 KB
  fact_orders_min.parquet             10172.6 KB
  night_store_cost.parquet                1.7 KB

=== tests (pytest) ===
...............................                                          [100%]
31 passed in 5.89s

ALL DONE in 153.7s
```

Additional Step 1 checks verified in the same session:
- `outputs/answers.json` vs `ANSWERS.md`: Q1–Q12 match (`night_margin_per_order = -21.52`, `store-nights = 896` = 16 stores x 56 nights).
- Repo hygiene: `.streamlit/secrets.toml` absent (only `.streamlit/secrets.toml.example` present); no API keys or tokens in repo files.
- `report/Zippto_Report.pdf` present (9 pages); page 1 is `Zippto - Night Owl: CFO memo (data through 22 Nov 2026)`.

## My own checks (write these yourself)

1. **A number I recomputed by hand:**
   - What I checked and tool/method used:
   - My number vs pipeline number:
2. **Something I disagreed with:**
   - What it was and why:
3. **Something I changed:**
   - What I changed and its effect:

