-- 05_answers.sql
-- The 12 business questions. One materialised table per answer.
-- src/build_answers.py extracts the text between "-- Qn BEGIN" / "-- Qn END"
-- so the query stored in answers.json is literally the query that ran.

-- Q1 BEGIN
CREATE OR REPLACE TABLE answer_q1 AS
SELECT COUNT(*) AS delivered_orders
FROM orders_clean;
-- Q1 END

-- Q2 BEGIN
CREATE OR REPLACE TABLE answer_q2 AS
SELECT
    city,
    SUM(gmv)                    AS gmv_gross,
    SUM(refund_gmv)             AS refund_gmv,          -- negative
    SUM(gmv) + SUM(refund_gmv)  AS net_gmv,
    SUM(n_orders)               AS n_orders
FROM agg_city_nd
WHERE since_launch
GROUP BY city
ORDER BY net_gmv DESC;
-- Q2 END

-- Q3 BEGIN
CREATE OR REPLACE TABLE answer_q3 AS
SELECT
    100.0 * SUM(n_orders) FILTER (WHERE is_night)
        / SUM(n_orders)                          AS night_share_pct,
    SUM(n_orders) FILTER (WHERE is_night)        AS night_orders,
    SUM(n_orders)                                AS total_orders_since_launch
FROM agg_nd
WHERE since_launch;
-- Q3 END

-- Q4 BEGIN
CREATE OR REPLACE TABLE answer_q4 AS
SELECT
    is_night,
    COUNT(*)          AS n_orders,
    SUM(gmv)          AS gmv,
    AVG(gmv)          AS aov
FROM fact_orders
WHERE since_launch
GROUP BY is_night;
-- Q4 END

-- Q5 BEGIN
CREATE OR REPLACE TABLE answer_q5 AS
SELECT
    is_night,
    COUNT(*)                          AS n_orders,
    SUM(on_time::INT)                 AS n_on_time,
    100.0 * SUM(on_time::INT) / COUNT(*) AS on_time_pct
FROM fact_orders
WHERE since_launch
GROUP BY is_night;
-- Q5 END

-- Q6 BEGIN
CREATE OR REPLACE TABLE answer_q6 AS
SELECT
    is_night,
    n_orders,
    order_margin,
    night_store_cost,
    contribution_margin,
    contribution_margin / n_orders AS margin_per_order
FROM (
    SELECT is_night,
           SUM(n_orders)  AS n_orders,
           SUM(order_margin) AS order_margin,
           CASE WHEN is_night
                THEN (SELECT cost_inr FROM night_store_cost_totals WHERE scope = 'ALL')
                ELSE 0 END AS night_store_cost,
           SUM(order_margin)
             - CASE WHEN is_night
                    THEN (SELECT cost_inr FROM night_store_cost_totals WHERE scope = 'ALL')
                    ELSE 0 END AS contribution_margin
    FROM agg_nd
    WHERE since_launch
    GROUP BY is_night
) t;
-- Q6 END

-- Q7 BEGIN
CREATE OR REPLACE TABLE answer_q7 AS
WITH city_night AS (
    SELECT
        a.city,
        a.n_orders,
        a.order_margin,
        COALESCE(n.cost_inr, 0)                 AS night_store_cost,
        (a.order_margin - COALESCE(n.cost_inr, 0)) / a.n_orders
                                                AS margin_per_night_order
    FROM agg_city_nd a
    LEFT JOIN night_store_cost_totals n
           ON n.scope = 'CITY' AND n.city = a.city
    WHERE a.since_launch AND a.is_night
)
SELECT *,
       row_number() OVER (ORDER BY margin_per_night_order ASC) AS rank_worst
FROM city_night;
-- Q7 END

-- Q8 BEGIN
CREATE OR REPLACE TABLE answer_q8 AS
WITH night_customers AS (
    SELECT customer_id, COUNT(*) AS n_night_orders
    FROM fact_orders
    WHERE since_launch AND is_night
    GROUP BY 1
)
SELECT
    COUNT(*)                                        AS customers_with_night_order,
    COUNT(*) FILTER (WHERE n_night_orders >= 2)     AS customers_with_2plus,
    100.0 * COUNT(*) FILTER (WHERE n_night_orders >= 2) / COUNT(*)
                                                    AS night_repeat_rate_pct
FROM night_customers;
-- Q8 END

-- Q9 BEGIN
CREATE OR REPLACE TABLE answer_q9 AS
SELECT
    is_night,
    SUM(gmv)                                    AS gmv,
    -SUM(refund_gmv)                            AS refunded_gmv,   -- positive
    100.0 * -SUM(refund_gmv) / SUM(gmv)         AS refund_rate_pct
FROM agg_nd
WHERE since_launch
GROUP BY is_night;
-- Q9 END

-- Q10 BEGIN
CREATE OR REPLACE TABLE answer_q10 AS
SELECT
    (SELECT -rows_delta FROM dq_steps WHERE step_no = 1)
      + (SELECT -rows_delta FROM dq_steps WHERE step_no = 3)   AS duplicate_rows_removed,
    (SELECT -rows_delta FROM dq_steps WHERE step_no = 1)       AS exact_duplicate_rows,
    (SELECT -rows_delta FROM dq_steps WHERE step_no = 3)       AS repeated_order_id_rows,
    (SELECT COUNT(*) FROM raw_orders WHERE status = 'REFUNDED')
      - (SELECT COUNT(DISTINCT order_id) FROM raw_orders
         WHERE status = 'REFUNDED')                            AS refund_dup_rows_removed,
    (SELECT COUNT(*) FROM raw_orders WHERE status = 'REFUNDED') AS refund_rows_raw,
    (SELECT COUNT(DISTINCT order_id) FROM raw_orders
      WHERE status = 'REFUNDED')                               AS refund_rows_distinct;
-- Q10 END

-- Q11 BEGIN
CREATE OR REPLACE TABLE answer_q11 AS
SELECT
    COUNT(*) AS utc_stamped_raw_rows
FROM raw_orders
WHERE source_system = 'legacy_pos';
-- Q11 END

-- Q12 BEGIN
CREATE OR REPLACE TABLE answer_q12 AS
WITH assigned AS (
    SELECT experiment_group, COUNT(*) AS n_assigned
    FROM dim_experiment
    GROUP BY 1
),
night_orders AS (
    SELECT e.experiment_group,
           COUNT(f.order_id) AS n_night_orders
    FROM dim_experiment e
    LEFT JOIN fact_orders f
           ON f.customer_id = e.customer_id
          AND f.since_launch AND f.is_night
    GROUP BY 1
)
SELECT
    a.experiment_group,
    a.n_assigned,
    o.n_night_orders,
    o.n_night_orders::DOUBLE / a.n_assigned AS night_orders_per_user,
    100.0 * (o.n_night_orders::DOUBLE / a.n_assigned
             - MAX(CASE WHEN a.experiment_group = 'control'
                        THEN o.n_night_orders::DOUBLE / a.n_assigned END)
               OVER ())
        / MAX(CASE WHEN a.experiment_group = 'control'
                   THEN o.n_night_orders::DOUBLE / a.n_assigned END) OVER ()
        AS lift_vs_control_pct
FROM assigned a
JOIN night_orders o USING (experiment_group)
ORDER BY a.experiment_group;
-- Q12 END
