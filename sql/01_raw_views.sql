-- 01_raw_views.sql
-- Raw views over the three order parts plus dimension tables.
-- No business logic here: types are cast, nothing is dropped or changed.

CREATE OR REPLACE TABLE raw_orders AS
SELECT
    row_number() OVER ()                       AS row_id,
    order_id,
    customer_id,
    store_id,
    rider_id,
    city                                       AS city_raw,
    created_at                                 AS created_at_raw,
    source_system,
    status,
    TRY_CAST(gmv AS DOUBLE)                    AS gmv,
    TRY_CAST(discount AS DOUBLE)               AS discount,
    TRY_CAST(delivery_fee AS DOUBLE)           AS delivery_fee,
    promo_code,
    TRY_CAST(promised_minutes AS INT)          AS promised_minutes,
    TRY_CAST(delivered_minutes AS DOUBLE)      AS delivered_minutes,
    CASE WHEN is_test = 'True' THEN 1 ELSE 0 END AS is_test
FROM read_csv_auto(
    ['data/orders_part1.csv.gz', 'data/orders_part2.csv.gz', 'data/orders_part3.csv.gz'],
    header = true, all_varchar = true
);

CREATE OR REPLACE TABLE dim_stores AS
SELECT store_id, city, (night_enabled = 'True') AS night_enabled
FROM read_csv_auto('data/stores.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE dim_riders AS
SELECT rider_id, city
FROM read_csv_auto('data/riders.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE dim_customers AS
SELECT customer_id, city, TRY_CAST(signup_date AS DATE) AS signup_date
FROM read_csv_auto('data/customers.csv.gz', header = true, all_varchar = true);

CREATE OR REPLACE TABLE dim_experiment AS
SELECT customer_id, experiment_group, TRY_CAST(assigned_at AS DATE) AS assigned_at
FROM read_csv_auto('data/experiment_assignment.csv.gz', header = true, all_varchar = true);

CREATE OR REPLACE TABLE dim_rider_cost AS
SELECT TRY_CAST(hour AS INT) AS hour_ist, TRY_CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order
FROM read_csv_auto('data/cost_rider_by_hour.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE dim_cost_params AS
SELECT
    gross_margin_on_goods::DOUBLE                    AS gross_margin_on_goods,
    packaging_cost_per_order::DOUBLE                 AS packaging_cost_per_order,
    night_store_cost_per_store_per_night_inr::DOUBLE AS night_store_cost_per_store_per_night
FROM read_json_auto('data/cost_sheet.json');
