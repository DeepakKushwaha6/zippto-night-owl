-- 04_metrics.sql
-- Aggregates for the M2 waterfall (by night/day, city, hour band),
-- plus the dashboard grain (city x store x band x week x experiment group).
-- Every metric here is a SUM or COUNT of fact_orders so totals always
-- reconcile: sum(orders) = sum(cities) = sum(hours) = sum(weeks).

--------------------------------------------------------------------
-- headline: night vs day (since launch and all 16 weeks)
--------------------------------------------------------------------
CREATE OR REPLACE TABLE agg_nd AS
SELECT
    since_launch,
    is_night,
    COUNT(*)                                              AS n_orders,
    COUNT(DISTINCT customer_id)                           AS n_customers,
    SUM(gmv)                                              AS gmv,
    SUM(discount)                                         AS discount,
    SUM(net_revenue)                                      AS net_revenue,
    SUM(rider_cost)                                       AS rider_cost,
    SUM(packaging)                                        AS packaging,
    SUM(order_margin)                                     AS order_margin,
    SUM(order_margin_after_refunds)                       AS order_margin_after_refunds,
    SUM(on_time::INT)                                     AS n_on_time,
    COUNT(refund_gmv) FILTER (WHERE n_refunds > 0)        AS n_refunded_orders,
    SUM(refund_gmv)                                       AS refund_gmv
FROM fact_orders
GROUP BY 1, 2;

--------------------------------------------------------------------
-- by city x night/day (since launch)  -- Q2, Q7
--------------------------------------------------------------------
CREATE OR REPLACE TABLE agg_city_nd AS
SELECT
    since_launch,
    city,
    is_night,
    COUNT(*)                        AS n_orders,
    COUNT(DISTINCT customer_id)     AS n_customers,
    SUM(gmv)                        AS gmv,
    SUM(discount)                   AS discount,
    SUM(net_revenue)                AS net_revenue,
    SUM(rider_cost)                 AS rider_cost,
    SUM(packaging)                  AS packaging,
    SUM(order_margin)               AS order_margin,
    SUM(order_margin_after_refunds) AS order_margin_after_refunds,
    SUM(on_time::INT)               AS n_on_time,
    SUM(refund_gmv)                 AS refund_gmv
FROM fact_orders
GROUP BY 1, 2, 3;

--------------------------------------------------------------------
-- by hour band (since launch and all weeks) -- M2 waterfall bands
--------------------------------------------------------------------
CREATE OR REPLACE TABLE agg_band AS
SELECT
    since_launch,
    hour_band,
    is_night,
    COUNT(*)                        AS n_orders,
    COUNT(DISTINCT customer_id)     AS n_customers,
    SUM(gmv)                        AS gmv,
    SUM(discount)                   AS discount,
    SUM(net_revenue)                AS net_revenue,
    SUM(rider_cost)                 AS rider_cost,
    SUM(packaging)                  AS packaging,
    SUM(order_margin)               AS order_margin,
    SUM(order_margin_after_refunds) AS order_margin_after_refunds,
    SUM(on_time::INT)               AS n_on_time,
    SUM(refund_gmv)                 AS refund_gmv
FROM fact_orders
GROUP BY 1, 2, 3;

--------------------------------------------------------------------
-- city x hour band (since launch) -- M2 detail + report tables
--------------------------------------------------------------------
CREATE OR REPLACE TABLE agg_city_band AS
SELECT
    since_launch,
    city,
    hour_band,
    is_night,
    COUNT(*)                        AS n_orders,
    SUM(gmv)                        AS gmv,
    SUM(discount)                   AS discount,
    SUM(net_revenue)                AS net_revenue,
    SUM(rider_cost)                 AS rider_cost,
    SUM(packaging)                  AS packaging,
    SUM(order_margin)               AS order_margin,
    SUM(order_margin_after_refunds) AS order_margin_after_refunds,
    SUM(on_time::INT)               AS n_on_time,
    SUM(refund_gmv)                 AS refund_gmv
FROM fact_orders
GROUP BY 1, 2, 3, 4;

--------------------------------------------------------------------
-- waterfall lines for report: GMV -> discount -> net revenue ->
-- rider -> packaging -> night store -> contribution margin
--------------------------------------------------------------------
CREATE OR REPLACE TABLE waterfall AS
SELECT scope, bucket, n_orders,
       gmv, discount,
       gmv - discount                          AS gmv_after_discount,
       commission,
       delivery_fees,
       net_revenue,
       rider_cost,
       packaging,
       variable_margin,
       night_store_cost,
       contribution_margin
FROM (
    SELECT 'NIGHT_DAY' AS scope,
           CASE WHEN is_night THEN 'night (00-04)' ELSE 'day (04-24)' END AS bucket,
           COUNT(*) AS n_orders, SUM(gmv) AS gmv, SUM(discount) AS discount,
           SUM(p.gross_margin_on_goods * (gmv - discount)) AS commission,
           SUM(delivery_fee) AS delivery_fees,
           SUM(net_revenue) AS net_revenue,
           SUM(rider_cost) AS rider_cost, SUM(packaging) AS packaging,
           SUM(order_margin) AS variable_margin,
           CASE WHEN is_night
                THEN (SELECT cost_inr FROM night_store_cost_totals WHERE scope='ALL')
                ELSE 0 END AS night_store_cost,
           SUM(order_margin)
             - CASE WHEN is_night
                    THEN (SELECT cost_inr FROM night_store_cost_totals WHERE scope='ALL')
                    ELSE 0 END AS contribution_margin
    FROM fact_orders CROSS JOIN dim_cost_params p
    WHERE since_launch
    GROUP BY 1, 2, is_night
    UNION ALL
    SELECT 'CITY', city, COUNT(*), SUM(gmv), SUM(discount),
           SUM(p.gross_margin_on_goods * (gmv - discount)),
           SUM(delivery_fee), SUM(net_revenue), SUM(rider_cost), SUM(packaging),
           SUM(order_margin),
           COALESCE((SELECT cost_inr FROM night_store_cost_totals n
                     WHERE n.scope='CITY' AND n.city = f.city), 0),
           SUM(order_margin) - COALESCE((SELECT cost_inr FROM night_store_cost_totals n
                     WHERE n.scope='CITY' AND n.city = f.city), 0)
    FROM fact_orders f CROSS JOIN dim_cost_params p
    WHERE since_launch
    GROUP BY 1, 2
    UNION ALL
    SELECT 'CITY_NIGHT', city, COUNT(*), SUM(gmv), SUM(discount),
           SUM(p.gross_margin_on_goods * (gmv - discount)),
           SUM(delivery_fee), SUM(net_revenue), SUM(rider_cost), SUM(packaging),
           SUM(order_margin),
           COALESCE((SELECT cost_inr FROM night_store_cost_totals n
                     WHERE n.scope='CITY' AND n.city = f.city), 0),
           SUM(order_margin) - COALESCE((SELECT cost_inr FROM night_store_cost_totals n
                     WHERE n.scope='CITY' AND n.city = f.city), 0)
    FROM fact_orders f CROSS JOIN dim_cost_params p
    WHERE since_launch AND is_night
    GROUP BY 1, 2
    UNION ALL
    SELECT 'CITY_DAY', city, COUNT(*), SUM(gmv), SUM(discount),
           SUM(p.gross_margin_on_goods * (gmv - discount)),
           SUM(delivery_fee), SUM(net_revenue), SUM(rider_cost), SUM(packaging),
           SUM(order_margin), 0.0, SUM(order_margin)
    FROM fact_orders f CROSS JOIN dim_cost_params p
    WHERE since_launch AND NOT is_night
    GROUP BY 1, 2
    UNION ALL
    SELECT 'BAND', hour_band, COUNT(*), SUM(gmv), SUM(discount),
           SUM(p.gross_margin_on_goods * (gmv - discount)),
           SUM(delivery_fee), SUM(net_revenue), SUM(rider_cost), SUM(packaging),
           SUM(order_margin),
           CASE WHEN is_night
                THEN (SELECT cost_inr FROM night_store_cost_totals WHERE scope='ALL')
                ELSE 0 END,
           SUM(order_margin) - CASE WHEN is_night
                THEN (SELECT cost_inr FROM night_store_cost_totals WHERE scope='ALL')
                ELSE 0 END
    FROM fact_orders CROSS JOIN dim_cost_params p
    WHERE since_launch
    GROUP BY 1, 2, is_night
) w;

--------------------------------------------------------------------
-- dashboard grain: city x store x hour_band x week x experiment group
--------------------------------------------------------------------
CREATE OR REPLACE TABLE agg_dashboard AS
SELECT
    city,
    store_id,
    hour_band,
    is_night,
    week_index,
    experiment_group,
    COUNT(*)                                        AS n_orders,
    COUNT(DISTINCT customer_id)                     AS n_customers,
    SUM(gmv)                                        AS gmv,
    SUM(discount)                                   AS discount,
    SUM(net_revenue)                                AS net_revenue,
    SUM(rider_cost)                                 AS rider_cost,
    SUM(packaging)                                  AS packaging,
    SUM(order_margin)                               AS order_margin,
    SUM(order_margin_after_refunds)                 AS order_margin_after_refunds,
    SUM(on_time::INT)                               AS n_on_time,
    SUM(refund_gmv)                                 AS refund_gmv,
    SUM(n_refunds)                                  AS n_refunds
FROM fact_orders
GROUP BY 1, 2, 3, 4, 5, 6;

--------------------------------------------------------------------
-- experiment: weekly x group aggregates (denominator = assigned users)
--------------------------------------------------------------------
CREATE OR REPLACE TABLE exp_weekly_group AS
WITH assigned AS (
    SELECT experiment_group, COUNT(*) AS n_assigned
    FROM dim_experiment GROUP BY 1
),
weeks AS (
    SELECT DISTINCT week_index FROM fact_orders WHERE since_launch
),
orders_wk AS (
    SELECT experiment_group, week_index,
           COUNT(*)                                     AS n_orders,
           COUNT(*) FILTER (WHERE is_night)             AS n_night_orders,
           COUNT(DISTINCT customer_id)                  AS n_active_users,
           SUM(gmv)                                     AS gmv,
           SUM(order_margin)                            AS order_margin,
           SUM(order_margin) FILTER (WHERE is_night)    AS night_order_margin,
           SUM(delivery_fee)                            AS delivery_fees
    FROM fact_orders
    WHERE since_launch
    GROUP BY 1, 2
)
SELECT a.experiment_group,
       w.week_index,
       a.n_assigned,
       COALESCE(o.n_orders, 0)           AS n_orders,
       COALESCE(o.n_night_orders, 0)     AS n_night_orders,
       COALESCE(o.n_active_users, 0)     AS n_active_users,
       COALESCE(o.gmv, 0)                AS gmv,
       COALESCE(o.order_margin, 0)       AS order_margin,
       COALESCE(o.night_order_margin, 0) AS night_order_margin,
       COALESCE(o.delivery_fees, 0)      AS delivery_fees
FROM assigned a
CROSS JOIN weeks w
LEFT JOIN orders_wk o
       ON o.experiment_group = a.experiment_group AND o.week_index = w.week_index
ORDER BY 1, 2;
