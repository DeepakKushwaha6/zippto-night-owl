-- 08_dashboard_agg.sql
-- Export small pre-aggregated parquet files for the Streamlit dashboard
-- plus a column-pruned orders parquet used for the drill-down order list.
-- Everything is written under outputs/.

COPY (SELECT * FROM agg_dashboard)
    TO 'outputs/agg_dashboard.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

COPY (
    SELECT order_id, customer_id, store_id, city, hour_band, hour_ist,
           week_index, week_start, is_night, since_launch, experiment_group,
           created_at_ist, gmv, discount, delivery_fee, net_revenue,
           rider_cost, packaging, order_margin, order_margin_after_refunds,
           promised_minutes, delivered_minutes, on_time, promo_code,
           n_refunds, refund_gmv
    FROM fact_orders
) TO 'outputs/fact_orders_min.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

COPY (SELECT * FROM night_store_cost)
    TO 'outputs/night_store_cost.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

COPY (SELECT * FROM exp_user_level ORDER BY customer_id)
    TO 'outputs/exp_user_level.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

COPY (SELECT * FROM exp_weekly_group)
    TO 'outputs/exp_weekly_group.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

COPY (SELECT * FROM exp_user_week)
    TO 'outputs/exp_user_week.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

COPY (SELECT * FROM bonus_weekly_night_city)
    TO 'outputs/bonus_weekly_night_city.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

COPY (SELECT * FROM ask_questions)
    TO 'outputs/ask_questions.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);

-- small aggregates also exported as CSV for the report builder
COPY (SELECT * FROM agg_nd)                 TO 'outputs/agg_nd.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM agg_city_nd)            TO 'outputs/agg_city_nd.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM agg_band)               TO 'outputs/agg_band.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM agg_city_band)          TO 'outputs/agg_city_band.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM waterfall)              TO 'outputs/waterfall.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM dq_steps)               TO 'outputs/dq_steps.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM dq_checks)              TO 'outputs/dq_checks.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM dq_dedup_rules)         TO 'outputs/dq_dedup_rules.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM dq_dup_differences)     TO 'outputs/dq_dup_differences.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM dq_normalisation)       TO 'outputs/dq_normalisation.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM night_store_cost_totals) TO 'outputs/night_store_cost_totals.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q1)              TO 'outputs/answer_q1.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q2)              TO 'outputs/answer_q2.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q3)              TO 'outputs/answer_q3.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q4)              TO 'outputs/answer_q4.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q5)              TO 'outputs/answer_q5.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q6)              TO 'outputs/answer_q6.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q7)              TO 'outputs/answer_q7.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q8)              TO 'outputs/answer_q8.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q9)              TO 'outputs/answer_q9.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q10)             TO 'outputs/answer_q10.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q11)             TO 'outputs/answer_q11.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM answer_q12)             TO 'outputs/answer_q12.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM exp_groups)             TO 'outputs/exp_groups.csv' (FORMAT CSV, HEADER);
COPY (SELECT * FROM exp_balance_city)       TO 'outputs/exp_balance_city.csv' (FORMAT CSV, HEADER);
