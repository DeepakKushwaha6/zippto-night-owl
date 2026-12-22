# ASSUMPTIONS.md

Every ambiguous choice made while building this project, its effect on the
numbers, and why it is the most defensible option. Nothing here was left
implicit in the code.

## Time and windows

1. **`source_system = app` rows are IST, `legacy_pos` rows are UTC** (the latter
   end in "Z"). Legacy rows are converted **+5:30 before any date, hour,
   night/day or launch filter**. *Effect:* ~102,224 rows shift hour; without the
   conversion they would land in the wrong night/day band and the wrong launch
   window. Verified: after conversion both sources have the same hour-of-day
   profile (evening peak, 04:00-05:00 trough).
2. **Night = 00:00 to before 04:00 IST** (hours 0,1,2,3). Hour 04:00 is day.
   *Effect:* defines Q3-Q7, Q9, Q12 and the 00-04 waterfall band.
3. **Since launch = created_at >= 2026-09-28 00:00:00 IST** (inclusive).
   *Effect:* splits all "since launch" answers; launch falls exactly on the
   Monday of week index 8 (weeks start Monday 2026-08-03).
4. **Week index = Monday-based weeks from 2026-08-03 (week 0)**; launch = week 8.
   *Effect:* dashboard week filter and novelty tests. Week 16 contains a single
   partial day (data ends 2026-11-23 05:03 IST), so weekly novelty/forecast
   tests use complete weeks 8-15 only.
5. **The last calendar day is truncated** (no orders after 05:03 IST on
   2026-11-23). We keep those rows as-is rather than dropping the day.
   *Effect:* day metrics for 23 Nov cover ~1 hour of demand; at typical
   volumes that is <0.2% of day orders - too small to move any answer's
   rounding, and dropping a day would break "all 16 weeks".

## Cleaning

6. **City mapping**: trim + lowercase then map 13 raw spellings to Bengaluru /
   Mumbai / Gurugram / Hyderabad (Bombay/mumbai -> Mumbai, BLR/bangalore ->
   Bengaluru, Gurgaon -> Gurugram, Hyd -> Hyderabad). *Effect:* Q2/Q7 city
   rankings; verified 0 mismatches against stores, riders and customers after
   mapping.
7. **De-duplication order (chosen rule C):** drop byte-identical rows first,
   normalise city/timezone, then keep the first row per `order_id`.
   *Effect:* 1,133 + 2,569 = **3,702** rows removed. Alternative rule D
   (normalise first, then value-identical) removes the same 3,702 with a
   different split (2,155 + 1,547). All repeated ids are identical on business
   columns after normalisation (0 ids differ on gmv/fee/store/rider/customer),
   so no money total can change under any of these rules.
8. **Test rows**: `is_test = True` (917 rows / 900 distinct ids, T-prefixed ids,
   customer C_TEST_QA, GMV = 1) are removed before every metric.
   *Effect:* Q1 lower by 900; GMV/margin unpolluted.
9. **CANCELLED orders are excluded everywhere**; delivered_minutes is null only
   for non-delivered rows (0 nulls among delivered - checked).
10. **Refunds** (status REFUNDED, negative GMV, order_id ends "-R"): suffix
    stripped and linked to the base order; the base order's **city, timestamp
    and night/day flag** are used for every refund metric. 0 orphans. The
    refund row's own timestamp is ignored. *Effect:* Q2, Q9.
11. **Refund rows are not orders** and never enter order counts (Q1, Q3, Q4...).

## Economics

12. **Net revenue = 22% x (GMV - discount) + delivery fee**; packaging = INR 7;
    rider cost by IST hour from `cost_rider_by_hour.csv` (58 at hours 0-3, 42 at
    4-5 and 22-23, 34 otherwise). *Effect:* every margin number.
13. **Night store cost calendar** = every night-enabled store (16) x every night
    date from 2026-09-28 through the last date present in the raw data
    (2026-11-22) = 56 nights = 896 store-nights = **INR 20,60,800**. Built with
    generate_series over dates, never from orders, so empty store-nights are
    included. *Effect:* Q6/Q7 night margins; each city carries INR 515,200
    (4 stores x 56 nights).
14. **Store cost is subtracted only at aggregate level** (never stored on the
    order row), so per-order "margin" in the dashboard is before store cost and
    the fixed cost is shown as its own line. *Effect:* avoids inventing a
    per-order allocation that would change with filters.
15. **Refund sensitivity** deducts only the 22% commission on refunded GMV
    (refund rows carry delivery_fee = 0, so no fee reversal; packaging and rider
    cost were already incurred). *Effect:* M2 sensitivity row - night stays
    negative after refunds.
16. **Dashboard store-cost rule under filters:** cost = 2,300 x selected cities'
    night-enabled stores x nights in the selected weeks; 0 if the 00-04 band is
    out of scope; **not allocated to a single experiment group** (reported as
    "not allocated" with the rule stated) because the same fixed store-nights
    are incurred whichever arm we look at.

## Experiment

17. **Intention to treat**: denominator = all assigned users in each group
    (21,098 free_delivery / 20,902 control), including zero-order users.
    *Effect:* Q12 and every M4 metric.
18. **Pre-launch night orders are identically zero** for all 42,000 users
    (night delivery did not exist before 2026-09-28). Therefore: balance tests
    on pre-night orders and a night-orders DiD are undefined; CUPED for night
    orders uses **pre-launch total orders** as the covariate, and margin CUPED
    uses pre-launch margin. *Effect:* stated wherever these appear.
19. **Per-user margin including store cost** allocates each city's fixed night
    store cost as (city cost) / (assigned users in that city) - the same rule
    for both arms. Primary ITT margin metric is variable margin per user (which
    already includes the lost INR 25 night delivery fees).
20. **Significance level 5%, two-sided, no multiple-comparison correction**
    (the report says so and lists it as a risk). Bootstrap CIs use 2,000
    user-level resamples with seed 42.

## Bonus

21. **Spillover matching**: same city, nearest pre-launch day orders, greedy
    without replacement, **seeded shuffle first** (without the shuffle, ties
    broke on customer tenure and biased matches - see AI_LOG.md). Descriptive
    only; no causal claim.
22. **Forecast**: OLS linear trend per city on complete since-launch weeks
    (8-15), forecasting weeks 16-19 with classical 95% prediction intervals;
    backtest trains on 8-13, tests 14-15 against a last-value naive baseline.
    *Effect:* the model does not beat naive in backtest - reported honestly.
23. **Dashboard repeat rate** = share of customers *within the current filter*
    with at least 2 orders in that scope (computed from the order-level parquet
    so cross-cell repeats are counted correctly). Q8's night repeat rate is a
    different, since-launch definition - both are labelled where shown.
