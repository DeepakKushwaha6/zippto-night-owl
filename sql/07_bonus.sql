-- 07_bonus.sql
-- Bonus inputs: (a) day-order spillover of night users (user-level stats in
-- Python from exp_user_level), (b) weekly night demand by city for the
-- 4-week forecast, (c) canned "Ask the data" questions.

-- (b) weekly night orders by city. Complete weeks only: week_index 8..15
-- (launch week 8 = 2026-09-28 .. through 2026-11-22; week 16 contains a
-- single partial day and is excluded from training/backtest).
CREATE OR REPLACE TABLE bonus_weekly_night_city AS
SELECT
    city,
    week_index,
    MIN(week_start)                                   AS week_start,
    COUNT(*)                                          AS n_night_orders,
    COUNT(DISTINCT customer_id)                       AS n_night_customers,
    SUM(gmv)                                          AS gmv,
    SUM(order_margin)                                 AS order_margin
FROM fact_orders
WHERE is_night AND since_launch AND week_index BETWEEN 8 AND 15
GROUP BY 1, 2
ORDER BY 1, 2;

-- (c) safe parameterised questions for the "Ask the data" tab.
-- Each row is a fixed, read-only SELECT; parameters are supplied by the UI
-- (city / hour band / experiment group). No free-form SQL is executed
-- unless the optional LLM mode is enabled (and even then: SELECT only).
CREATE OR REPLACE TABLE ask_questions AS
SELECT * FROM (VALUES
    ('Q1', 'How many delivered orders are there after cleaning, all 16 weeks?',
     'SELECT delivered_orders AS value FROM answer_q1',
     'none'),
    ('Q2', 'What is the night order share since launch (%)?',
     'SELECT night_share_pct AS value FROM answer_q3',
     'none'),
    ('Q3', 'What is the AOV of night vs day orders since launch?',
     'SELECT CASE WHEN is_night THEN ''night'' ELSE ''day'' END AS period,
             round(aov, 2) AS aov_inr, n_orders
      FROM answer_q4 ORDER BY is_night DESC',
     'none'),
    ('Q4', 'What is the on-time % for night vs day since launch?',
     'SELECT CASE WHEN is_night THEN ''night'' ELSE ''day'' END AS period,
             round(on_time_pct, 2) AS on_time_pct, n_orders
      FROM answer_q5 ORDER BY is_night DESC',
     'none'),
    ('Q5', 'What is the contribution margin per order, night vs day, since launch?',
     'SELECT CASE WHEN is_night THEN ''night'' ELSE ''day'' END AS period,
             round(margin_per_order, 2) AS margin_per_order_inr, n_orders
      FROM answer_q6 ORDER BY is_night DESC',
     'none'),
    ('Q6', 'Rank cities by net GMV since launch.',
     'SELECT city, round(net_gmv, 0) AS net_gmv_inr, n_orders FROM answer_q2',
     'none'),
    ('Q7', 'Which city has the worst contribution margin per night order?',
     'SELECT city, round(margin_per_night_order, 2) AS margin_per_night_order_inr,
             n_orders, night_store_cost
      FROM answer_q7 ORDER BY rank_worst',
     'none'),
    ('Q8', 'What is the night repeat rate since launch?',
     'SELECT round(night_repeat_rate_pct, 2) AS repeat_rate_pct,
             customers_with_night_order AS customers, customers_with_2plus
      FROM answer_q8',
     'none'),
    ('Q9', 'What is the refund rate for night vs day since launch?',
     'SELECT CASE WHEN is_night THEN ''night'' ELSE ''day'' END AS period,
             round(refund_rate_pct, 3) AS refund_rate_pct, gmv, refunded_gmv
      FROM answer_q9 ORDER BY is_night DESC',
     'none'),
    ('Q10', 'Night orders per assigned user by experiment group (intention to treat).',
     'SELECT experiment_group, n_assigned, n_night_orders,
             round(night_orders_per_user, 4) AS per_user, lift_vs_control_pct
      FROM answer_q12',
     'none'),
    ('Q11', 'Orders, GMV and margin for one city and hour band.',
     'SELECT city, hour_band, sum(n_orders) AS orders, round(sum(gmv),0) AS gmv_inr,
             round(sum(order_margin),0) AS margin_inr
      FROM agg_dashboard
      WHERE (? = ''ALL'' OR city = ?) AND (? = ''ALL'' OR hour_band = ?)
      GROUP BY 1, 2 ORDER BY 1, 2',
     'city,hour_band'),
    ('Q12', 'Weekly night orders per assigned user by experiment group.',
     'SELECT week_index, experiment_group, n_assigned, n_night_orders,
             round(n_night_orders::DOUBLE / n_assigned, 4) AS per_user
      FROM exp_weekly_group ORDER BY week_index, experiment_group',
     'none'),
    ('Q13', 'How many night orders did each city place since launch?',
     'SELECT city, sum(n_orders) AS night_orders, round(sum(order_margin),0) AS margin_inr
      FROM agg_city_nd WHERE since_launch AND is_night
      GROUP BY 1 ORDER BY night_orders DESC',
     'none'),
    ('Q14', 'What did the fixed night store cost us since launch?',
     'SELECT scope, city, week_index, cost_inr, store_nights
      FROM night_store_cost_totals WHERE scope IN (''ALL'', ''CITY'')
      ORDER BY scope, city',
     'none')
) AS t(question_id, question, sql_text, params);
