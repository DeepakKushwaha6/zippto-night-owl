-- 03_economics.sql
-- Order-level unit economics + the store x date night calendar.
-- All cost parameters come from cost_sheet.json / cost_rider_by_hour.csv.

--------------------------------------------------------------------
-- hour band (00-04 is night; everything else day)
--------------------------------------------------------------------
CREATE OR REPLACE VIEW v_hour_band AS
SELECT hour_ist,
       CASE
           WHEN hour_ist BETWEEN 0  AND 3  THEN '00-04'
           WHEN hour_ist BETWEEN 4  AND 7  THEN '04-08'
           WHEN hour_ist BETWEEN 8  AND 11 THEN '08-12'
           WHEN hour_ist BETWEEN 12 AND 15 THEN '12-16'
           WHEN hour_ist BETWEEN 16 AND 19 THEN '16-20'
           ELSE '20-24'
       END AS hour_band
FROM (SELECT unnest(generate_series(0, 23)) AS hour_ist) h;

--------------------------------------------------------------------
-- fact_orders: one row per cleaned delivered order with margin pieces
-- order_margin = net revenue - rider cost (by IST hour) - packaging.
-- Night store cost is NOT in here: it is a fixed cost of the store-night
-- (see dim_store_nights) and is subtracted only at aggregate level.
--------------------------------------------------------------------
CREATE OR REPLACE TABLE fact_orders AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city,
    o.created_at_ist,
    CAST(o.created_at_ist AS DATE)                          AS order_date,
    CAST(o.created_at_ist AS TIME)                          AS order_time,
    hour(o.created_at_ist)                                  AS hour_ist,
    b.hour_band,
    (hour(o.created_at_ist) < 4)                            AS is_night,
    CAST(o.created_at_ist AS DATE) >= DATE '2026-09-28'     AS since_launch,
    CAST(o.created_at_ist AS DATE) - (CAST(strftime(CAST(o.created_at_ist AS DATE), '%u') AS INT) - 1)
                                                             AS week_start,
    CAST((CAST(o.created_at_ist AS DATE)
          - (CAST(strftime(CAST(o.created_at_ist AS DATE), '%u') AS INT) - 1)
          - DATE '2026-08-03') / 7 AS INT)                  AS week_index,
    o.gmv,
    o.discount,
    o.delivery_fee,
    p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
                                                             AS net_revenue,
    c.rider_cost_per_order                                  AS rider_cost,
    p.packaging_cost_per_order                              AS packaging,
    (p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee)
        - c.rider_cost_per_order - p.packaging_cost_per_order AS order_margin,
    o.promised_minutes,
    o.delivered_minutes,
    (o.delivered_minutes <= o.promised_minutes)             AS on_time,
    o.promo_code,
    e.experiment_group,
    COALESCE(rf.n_refunds, 0)                               AS n_refunds,
    COALESCE(rf.refund_gmv, 0.0)                            AS refund_gmv,
    -- margin after deducting the 22% commission we can't keep on refunded goods
    (p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee)
        - c.rider_cost_per_order - p.packaging_cost_per_order
        + p.gross_margin_on_goods * COALESCE(rf.refund_gmv, 0.0) AS order_margin_after_refunds
FROM orders_clean o
JOIN v_hour_band b       ON b.hour_ist = hour(o.created_at_ist)
JOIN dim_rider_cost c    ON c.hour_ist = hour(o.created_at_ist)
CROSS JOIN dim_cost_params p
JOIN dim_experiment e    USING (customer_id)
LEFT JOIN (
    SELECT order_id, COUNT(*) AS n_refunds, SUM(refund_gmv) AS refund_gmv
    FROM refunds_clean GROUP BY 1
) rf USING (order_id);

--------------------------------------------------------------------
-- store x date night calendar.
-- Built from stores x every night since launch (generate_series),
-- NEVER from orders: store-nights with zero orders still cost money.
--------------------------------------------------------------------
CREATE OR REPLACE TABLE dim_nights AS
WITH bounds AS (
    SELECT DATE '2026-09-28' AS launch_date,
           MAX(CAST(created_at_ist AS DATE)) AS max_date
    FROM orders_clean
)
SELECT launch_date + CAST(g AS INT) AS night_date
FROM bounds, range(0, datediff('day', launch_date, max_date) + 1) t(g);

CREATE OR REPLACE TABLE dim_store_nights AS
SELECT
    s.store_id,
    s.city,
    n.night_date,
    -- Monday-anchored week, identical to fact_orders.week_index, so that a
    -- night is charged to the same week as the orders placed that night.
    CAST((n.night_date
          - (CAST(strftime(n.night_date, '%u') AS INT) - 1)
          - DATE '2026-08-03') / 7 AS INT)                   AS week_index,
    p.night_store_cost_per_store_per_night                   AS cost_inr
FROM dim_stores s
CROSS JOIN dim_nights n
CROSS JOIN dim_cost_params p
WHERE s.night_enabled;

CREATE OR REPLACE TABLE night_store_cost AS
SELECT city, week_index, night_date, store_id, cost_inr
FROM dim_store_nights;

-- convenience totals used by answers / report / dashboard
CREATE OR REPLACE TABLE night_store_cost_totals AS
SELECT 'ALL' AS scope, 'ALL' AS city, -1 AS week_index,
       SUM(cost_inr) AS cost_inr, COUNT(*) AS store_nights,
       COUNT(DISTINCT store_id) AS stores, COUNT(DISTINCT night_date) AS nights
FROM dim_store_nights
UNION ALL
SELECT 'CITY', city, -1, SUM(cost_inr), COUNT(*),
       COUNT(DISTINCT store_id), COUNT(DISTINCT night_date)
FROM dim_store_nights GROUP BY city
UNION ALL
SELECT 'CITY_WEEK', city, week_index, SUM(cost_inr), COUNT(*),
       COUNT(DISTINCT store_id), COUNT(DISTINCT night_date)
FROM dim_store_nights GROUP BY city, week_index
UNION ALL
SELECT 'WEEK', 'ALL', week_index, SUM(cost_inr), COUNT(*),
       COUNT(DISTINCT store_id), COUNT(DISTINCT night_date)
FROM dim_store_nights GROUP BY week_index;
