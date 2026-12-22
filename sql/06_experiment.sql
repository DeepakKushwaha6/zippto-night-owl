-- 06_experiment.sql
-- Night free-delivery experiment: one row per ASSIGNED user (intention to treat).
-- Denominator = all assigned users, including those with zero orders.
-- Pre-launch  = 2026-08-03 .. 2026-09-27 (data start up to launch).
-- Post-launch = 2026-09-28 .. end of data.
-- Fixed night store cost is city-level, not per user: we allocate it as
-- (city night store cost) / (assigned users in that city) so a per-user
-- margin incl. store cost can be reported; the allocation rule is stated
-- everywhere it is used.

CREATE OR REPLACE TABLE exp_user_level AS
WITH pre AS (
    SELECT
        customer_id,
        COUNT(*)                                          AS pre_orders,
        SUM(gmv)                                          AS pre_gmv,
        COUNT(*) FILTER (WHERE is_night)                  AS pre_night_orders,
        SUM(gmv) FILTER (WHERE is_night)                  AS pre_night_gmv,
        COUNT(*) FILTER (WHERE NOT is_night)              AS pre_day_orders,
        SUM(gmv) FILTER (WHERE NOT is_night)              AS pre_day_gmv,
        SUM(order_margin)                                 AS pre_margin,
        SUM(order_margin) FILTER (WHERE is_night)         AS pre_night_margin,
        SUM(order_margin) FILTER (WHERE NOT is_night)     AS pre_day_margin
    FROM fact_orders
    WHERE NOT since_launch
    GROUP BY 1
),
post AS (
    SELECT
        customer_id,
        COUNT(*)                                          AS post_orders,
        SUM(gmv)                                          AS post_gmv,
        COUNT(*) FILTER (WHERE is_night)                  AS post_night_orders,
        SUM(gmv) FILTER (WHERE is_night)                  AS post_night_gmv,
        COUNT(*) FILTER (WHERE NOT is_night)              AS post_day_orders,
        SUM(gmv) FILTER (WHERE NOT is_night)              AS post_day_gmv,
        SUM(order_margin)                                 AS post_margin,
        SUM(order_margin) FILTER (WHERE is_night)         AS post_night_margin,
        SUM(order_margin) FILTER (WHERE NOT is_night)     AS post_day_margin,
        SUM(delivery_fee)                                 AS post_delivery_fees,
        SUM(delivery_fee) FILTER (WHERE is_night)         AS post_night_delivery_fees,
        SUM(refund_gmv)                                   AS post_refund_gmv,
        SUM(on_time::INT)                                 AS post_on_time,
        COUNT(*) FILTER (WHERE n_refunds > 0)             AS post_refunded_orders
    FROM fact_orders
    WHERE since_launch
    GROUP BY 1
),
city_store_cost AS (
    SELECT city, SUM(cost_inr) AS city_night_store_cost
    FROM dim_store_nights GROUP BY 1
),
city_assigned AS (
    SELECT city, COUNT(*) AS n_assigned_city
    FROM dim_experiment e JOIN dim_customers c USING (customer_id)
    GROUP BY 1
)
SELECT
    e.customer_id,
    e.experiment_group,
    c.city,
    c.signup_date,
    e.assigned_at,
    -- pre-launch behaviour
    COALESCE(p.pre_orders, 0)                             AS pre_orders,
    COALESCE(p.pre_gmv, 0.0)                              AS pre_gmv,
    COALESCE(p.pre_night_orders, 0)                       AS pre_night_orders,
    COALESCE(p.pre_night_gmv, 0.0)                        AS pre_night_gmv,
    COALESCE(p.pre_day_orders, 0)                         AS pre_day_orders,
    COALESCE(p.pre_day_gmv, 0.0)                          AS pre_day_gmv,
    COALESCE(p.pre_margin, 0.0)                           AS pre_margin,
    COALESCE(p.pre_night_margin, 0.0)                     AS pre_night_margin,
    COALESCE(p.pre_day_margin, 0.0)                       AS pre_day_margin,
    -- post-launch (since launch) behaviour
    COALESCE(q.post_orders, 0)                            AS post_orders,
    COALESCE(q.post_gmv, 0.0)                             AS post_gmv,
    COALESCE(q.post_night_orders, 0)                      AS post_night_orders,
    COALESCE(q.post_night_gmv, 0.0)                       AS post_night_gmv,
    COALESCE(q.post_day_orders, 0)                        AS post_day_orders,
    COALESCE(q.post_day_gmv, 0.0)                         AS post_day_gmv,
    COALESCE(q.post_margin, 0.0)                          AS post_margin,
    COALESCE(q.post_night_margin, 0.0)                    AS post_night_margin,
    COALESCE(q.post_day_margin, 0.0)                      AS post_day_margin,
    COALESCE(q.post_delivery_fees, 0.0)                   AS post_delivery_fees,
    COALESCE(q.post_night_delivery_fees, 0.0)             AS post_night_delivery_fees,
    COALESCE(q.post_refund_gmv, 0.0)                      AS post_refund_gmv,
    COALESCE(q.post_on_time, 0)                           AS post_on_time,
    COALESCE(q.post_refunded_orders, 0)                   AS post_refunded_orders,
    CASE WHEN COALESCE(q.post_orders, 0) > 0 THEN 1 ELSE 0 END        AS any_post_order,
    CASE WHEN COALESCE(q.post_night_orders, 0) > 0 THEN 1 ELSE 0 END  AS any_post_night_order,
    -- fixed night store cost allocated to the user's city (rule stated in report)
    COALESCE(s.city_night_store_cost, 0.0) / NULLIF(a.n_assigned_city, 0)
                                                          AS allocated_night_store_cost
FROM dim_experiment e
JOIN dim_customers c      USING (customer_id)
LEFT JOIN pre p           USING (customer_id)
LEFT JOIN post q          USING (customer_id)
LEFT JOIN city_store_cost s ON s.city = c.city
LEFT JOIN city_assigned a   ON a.city = c.city;

-- sample ratio check input
CREATE OR REPLACE TABLE exp_groups AS
SELECT experiment_group, COUNT(*) AS n_assigned
FROM dim_experiment GROUP BY 1;

-- user x week panel since launch (for the novelty / trend tests)
CREATE OR REPLACE TABLE exp_user_week AS
SELECT
    e.customer_id,
    e.experiment_group,
    w.week_index,
    COUNT(f.order_id)                              AS n_orders,
    COUNT(f.order_id) FILTER (WHERE f.is_night)    AS n_night_orders,
    COALESCE(SUM(f.gmv), 0)                        AS gmv,
    COALESCE(SUM(f.order_margin), 0)               AS order_margin
FROM dim_experiment e
CROSS JOIN (SELECT DISTINCT week_index FROM fact_orders WHERE since_launch) w
LEFT JOIN fact_orders f
       ON f.customer_id = e.customer_id
      AND f.since_launch
      AND f.week_index = w.week_index
GROUP BY 1, 2, 3;

-- balance input: city mix by group
CREATE OR REPLACE TABLE exp_balance_city AS
SELECT experiment_group, city, COUNT(*) AS n
FROM dim_experiment e JOIN dim_customers c USING (customer_id)
GROUP BY 1, 2;
