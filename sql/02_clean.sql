-- 02_clean.sql
-- Cleaning pipeline with a row-count reconciliation at every step.
-- Steps (each one a table so counts are auditable):
--   s1 exact duplicate rows removed
--   s2 normalisation: city spelling + UTC->IST for legacy_pos (row count unchanged)
--   s3 de-duplication on business key order_id (row count changes)
--   s4 test rows removed (is_test / T-prefixed / customer C_TEST_QA)
--   s5 CANCELLED rows removed  -> orders_clean (DELIVERED only)
--   refunds are split off at s3 and linked to their base order

--------------------------------------------------------------------
-- s1. exact duplicate rows (all columns identical) removed
--------------------------------------------------------------------
CREATE OR REPLACE TABLE stg_s1 AS
SELECT DISTINCT
    order_id, customer_id, store_id, rider_id, city_raw, created_at_raw,
    source_system, status, gmv, discount, delivery_fee, promo_code,
    promised_minutes, delivered_minutes, is_test
FROM raw_orders;

--------------------------------------------------------------------
-- s2. normalisation (no rows added or removed)
--   * city: trim + canonical spelling -> Bengaluru / Mumbai / Gurugram / Hyderabad
--   * created_at: legacy_pos rows are UTC ("...Z"); convert to IST (+5:30).
--     app rows are already IST (verified by matching hour-of-day profiles).
--   * refunds: order_id ending -R linked to base order_id (suffix stripped)
--------------------------------------------------------------------
CREATE OR REPLACE TABLE stg_s2 AS
SELECT
    order_id,
    CASE lower(trim(city_raw))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
    END AS city,
    CASE
        WHEN source_system = 'legacy_pos'
            THEN TRY_CAST(created_at_raw AS TIMESTAMP) + INTERVAL 330 MINUTE
        ELSE TRY_CAST(created_at_raw AS TIMESTAMP)
    END AS created_at_ist,
    customer_id, store_id, rider_id, source_system, status,
    gmv, discount, delivery_fee, promo_code,
    promised_minutes, delivered_minutes, is_test,
    CASE WHEN status = 'REFUNDED' THEN 1 ELSE 0 END AS is_refund,
    CASE WHEN status = 'REFUNDED'
         THEN regexp_replace(order_id, '-R$', '')
         ELSE order_id END AS base_order_id
FROM stg_s1;

--------------------------------------------------------------------
-- s3. de-duplicate on the business key order_id.
-- After s2 every column of a repeated order_id is identical
-- (city spelling and timezone were the only differences), so the
-- choice of surviving row cannot change any number.
--------------------------------------------------------------------
CREATE OR REPLACE TABLE stg_s3 AS
SELECT * EXCLUDE (rn) FROM (
    SELECT *, row_number() OVER (
        PARTITION BY order_id ORDER BY row_id_
    ) AS rn
    FROM (SELECT *, row_number() OVER () AS row_id_ FROM stg_s2)
) t
WHERE rn = 1;

-- stg_s3 has no row_id_ column exposed; keep a clean copy
CREATE OR REPLACE TABLE stg_dedup AS
SELECT order_id, city, created_at_ist, customer_id, store_id, rider_id,
       source_system, status, gmv, discount, delivery_fee, promo_code,
       promised_minutes, delivered_minutes, is_test, is_refund, base_order_id
FROM stg_s3;

--------------------------------------------------------------------
-- s4. remove test rows (is_test = True; T-prefixed ids; customer C_TEST_QA)
--------------------------------------------------------------------
CREATE OR REPLACE TABLE stg_s4 AS
SELECT * FROM stg_dedup
WHERE is_test = 0
  AND order_id NOT LIKE 'T%'
  AND customer_id <> 'C_TEST_QA';

--------------------------------------------------------------------
-- s5. CANCELLED rows are excluded from all analysis
--------------------------------------------------------------------
CREATE OR REPLACE TABLE orders_clean AS
SELECT * FROM stg_s4
WHERE status = 'DELIVERED';

-- refunds: negative rows, status = REFUNDED, order_id suffix -R stripped.
-- Attributes (city, timestamp, night/day) are taken from the BASE order.
CREATE OR REPLACE TABLE refunds_clean AS
SELECT
    r.order_id            AS refund_id,
    r.base_order_id       AS order_id,
    b.city,
    b.created_at_ist,
    b.gmv                 AS base_gmv,
    r.gmv                 AS refund_gmv,
    b.store_id,
    b.customer_id,
    b.promised_minutes,
    b.delivered_minutes
FROM stg_s4 r
JOIN orders_clean b
  ON r.base_order_id = b.order_id
WHERE r.is_refund = 1;

--------------------------------------------------------------------
-- normalisation counts (computed, never typed)
--------------------------------------------------------------------
CREATE OR REPLACE TABLE dq_normalisation AS
SELECT
    (SELECT COUNT(*) FROM raw_orders
      WHERE source_system = 'legacy_pos')                      AS utc_rows,
    (SELECT COUNT(*) FROM raw_orders
      WHERE city_raw <> (CASE lower(trim(city_raw))
            WHEN 'bengaluru' THEN 'Bengaluru'
            WHEN 'bangalore' THEN 'Bengaluru'
            WHEN 'blr'       THEN 'Bengaluru'
            WHEN 'mumbai'    THEN 'Mumbai'
            WHEN 'bombay'    THEN 'Mumbai'
            WHEN 'gurgaon'   THEN 'Gurugram'
            WHEN 'gurugram'  THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad'
            WHEN 'hyd'       THEN 'Hyderabad'
            ELSE city_raw END))                                AS city_rows_canonicalised,
    (SELECT COUNT(*) FROM stg_s2
      WHERE created_at_ist IS NULL)                            AS unparseable_timestamps,
    (SELECT COUNT(DISTINCT city_raw) FROM raw_orders)          AS raw_city_spellings;

--------------------------------------------------------------------
-- row-count reconciliation (every number computed, never typed)
--------------------------------------------------------------------
CREATE OR REPLACE TABLE dq_steps AS
WITH s0 AS (SELECT COUNT(*) AS n FROM raw_orders),
     s1 AS (SELECT COUNT(*) AS n FROM stg_s1),
     s2 AS (SELECT COUNT(*) AS n FROM stg_s2),
     s3 AS (SELECT COUNT(*) AS n FROM stg_dedup),
     s4 AS (SELECT COUNT(*) AS n FROM stg_s4),
     s5 AS (SELECT COUNT(*) AS n FROM orders_clean),
     rf AS (SELECT COUNT(*) AS n FROM refunds_clean)
SELECT * FROM (
    SELECT 0 AS step_no, 'raw rows loaded (3 order parts)' AS step,
           0 AS rows_before, (SELECT n FROM s0) AS rows_after,
           (SELECT n FROM s0) AS rows_delta, 'orders_part1+2+3.csv' AS note
    UNION ALL
    SELECT 1, 'exact duplicate rows removed',
           (SELECT n FROM s0), (SELECT n FROM s1),
           (SELECT n FROM s1) - (SELECT n FROM s0),
           'all columns identical'
    UNION ALL
    SELECT 2, 'normalised: city spelling + UTC->IST (+5:30) for legacy_pos',
           (SELECT n FROM s1), (SELECT n FROM s2),
           (SELECT n FROM s2) - (SELECT n FROM s1),
           'row count unchanged by design'
    UNION ALL
    SELECT 3, 'de-duplicated on business key order_id',
           (SELECT n FROM s2), (SELECT n FROM s3),
           (SELECT n FROM s3) - (SELECT n FROM s2),
           'after normalisation every repeated id had identical columns'
    UNION ALL
    SELECT 4, 'test rows removed (is_test / T-prefix / C_TEST_QA)',
           (SELECT n FROM s3), (SELECT n FROM s4),
           (SELECT n FROM s4) - (SELECT n FROM s3),
           'test orders are not business orders'
    UNION ALL
    SELECT 5, 'CANCELLED rows removed (kept: DELIVERED + refund rows)',
           (SELECT n FROM s4), (SELECT n FROM s5) + (SELECT n FROM rf),
           (SELECT n FROM s5) + (SELECT n FROM rf) - (SELECT n FROM s4),
           'cancelled orders are excluded; refunds stay as separate rows'
    UNION ALL
    SELECT 6, 'delivered orders (analysis base, all 16 weeks)',
           (SELECT n FROM s5) + (SELECT n FROM rf), (SELECT n FROM s5),
           -(SELECT n FROM rf),
           'refund rows are not orders; see refunds_clean'
) q;

--------------------------------------------------------------------
-- data-quality checks (value must equal expected)
--------------------------------------------------------------------
CREATE OR REPLACE TABLE dq_checks AS
SELECT 'unique order_id in orders_clean' AS check_name,
       (SELECT COUNT(*) FROM orders_clean) AS value,
       (SELECT COUNT(DISTINCT order_id) FROM orders_clean) AS expected
UNION ALL
SELECT 'no test rows in orders_clean',
       (SELECT COUNT(*) FROM orders_clean WHERE is_test = 1
           OR order_id LIKE 'T%' OR customer_id = 'C_TEST_QA'),
       0
UNION ALL
SELECT 'only four canonical cities',
       (SELECT COUNT(DISTINCT city) FROM orders_clean), 4
UNION ALL
SELECT 'orders with city not in stores',
       (SELECT COUNT(*) FROM orders_clean o
        LEFT JOIN dim_stores s USING (store_id)
        WHERE s.store_id IS NULL OR s.city <> o.city), 0
UNION ALL
SELECT 'orders with city not matching rider',
       (SELECT COUNT(*) FROM orders_clean o
        LEFT JOIN dim_riders r USING (rider_id)
        WHERE r.rider_id IS NULL OR r.city <> o.city), 0
UNION ALL
SELECT 'orders with city not matching customer',
       (SELECT COUNT(*) FROM orders_clean o
        LEFT JOIN dim_customers c USING (customer_id)
        WHERE c.customer_id IS NULL OR c.city <> o.city), 0
UNION ALL
SELECT 'unassigned customers in orders_clean',
       (SELECT COUNT(*) FROM orders_clean o
        LEFT JOIN dim_experiment e USING (customer_id)
        WHERE e.customer_id IS NULL), 0
UNION ALL
SELECT 'delivered rows with null delivered_minutes',
       (SELECT COUNT(*) FROM orders_clean
        WHERE delivered_minutes IS NULL), 0
UNION ALL
SELECT 'night-hour orders at non-night-enabled stores',
       (SELECT COUNT(*) FROM orders_clean o
        JOIN dim_stores s USING (store_id)
        WHERE NOT s.night_enabled AND hour(o.created_at_ist) < 4), 0
UNION ALL
SELECT 'orders placed before customer signup date',
       (SELECT COUNT(*) FROM orders_clean o
        JOIN dim_customers c USING (customer_id)
        WHERE CAST(o.created_at_ist AS DATE) < c.signup_date), 0
UNION ALL
SELECT 'orphan refunds (no base delivered order)',
       (SELECT COUNT(*) FROM stg_s4 r
        WHERE r.is_refund = 1
          AND r.base_order_id NOT IN (SELECT order_id FROM orders_clean)),
       0
UNION ALL
SELECT 'refund rows whose base is not DELIVERED',
       (SELECT COUNT(*) FROM stg_s4 r
        WHERE r.is_refund = 1
          AND r.base_order_id IN (SELECT order_id FROM stg_s4
                                  WHERE status <> 'DELIVERED')),
       0
UNION ALL
SELECT 'unparseable timestamps',
       (SELECT COUNT(*) FROM stg_s2 WHERE created_at_ist IS NULL), 0
UNION ALL
SELECT 'discount greater than GMV (non-test)',
       (SELECT COUNT(*) FROM orders_clean WHERE discount > gmv), 0
UNION ALL
SELECT 'negative GMV in orders_clean',
       (SELECT COUNT(*) FROM orders_clean WHERE gmv <= 0), 0;

--------------------------------------------------------------------
-- alternative de-duplication rules (for the M1 data-quality table).
-- The total removed is 3,702 under every order_id-based rule; only the
-- split between "exact copy" and "repeated id" changes with the order of
-- operations (byte-exact first vs normalise first).
--------------------------------------------------------------------
CREATE OR REPLACE TABLE dq_dedup_rules AS
WITH n_raw AS (SELECT COUNT(*) n FROM raw_orders),
     n_s1  AS (SELECT COUNT(*) n FROM stg_s1),
     n_s2u AS (SELECT COUNT(*) n FROM (SELECT DISTINCT * FROM stg_s2)),
     n_kept AS (SELECT COUNT(*) n FROM stg_dedup)
SELECT 'A. no de-duplication' AS rule,
       (SELECT n FROM n_raw) AS rows_kept, 0 AS rows_removed,
       'double counting: every repeated row stays' AS note
UNION ALL
SELECT 'B. byte-identical copies only',
       (SELECT n FROM n_s1),
       (SELECT n FROM n_raw) - (SELECT n FROM n_s1),
       (SELECT CAST((SELECT n FROM n_raw) - (SELECT n FROM n_s1) AS VARCHAR)
        || ' exact copies removed; repeated order_ids remain - NOT safe') AS note
UNION ALL
SELECT 'C. byte-identical, then order_id after normalising (CHOSEN)',
       (SELECT n FROM n_kept),
       (SELECT n FROM n_raw) - (SELECT n FROM n_kept),
       (SELECT CAST((SELECT n FROM n_raw) - (SELECT n FROM n_s1) AS VARCHAR)
        || ' byte copies + '
        || CAST((SELECT n FROM n_s1) - (SELECT n FROM n_kept) AS VARCHAR)
        || ' repeated order_id rows') AS note
UNION ALL
SELECT 'D. normalise first, then value-identical + order_id (pandas route)',
       (SELECT n FROM n_kept),
       (SELECT n FROM n_raw) - (SELECT n FROM n_kept),
       (SELECT CAST((SELECT n FROM n_raw) - (SELECT n FROM n_s2u) AS VARCHAR)
        || ' value-identical rows + '
        || CAST((SELECT n FROM n_s2u) - (SELECT n FROM n_kept) AS VARCHAR)
        || ' repeated order_id rows; same final count as C') AS note;

-- breakdown of what differed between repeated order_ids (pre-normalisation)
CREATE OR REPLACE TABLE dq_dup_differences AS
SELECT 'city spelling' AS differs_on,
       (SELECT COUNT(*) FROM (
            SELECT order_id FROM stg_s1
            WHERE order_id IN (
                SELECT order_id FROM stg_s1 WHERE status <> 'REFUNDED'
                GROUP BY 1 HAVING COUNT(*) > 1)
            GROUP BY 1 HAVING COUNT(DISTINCT city_raw) > 1)) AS n_ids
UNION ALL
SELECT 'timestamp / source system (same instant after UTC->IST)',
       (SELECT COUNT(*) FROM (
            SELECT order_id FROM stg_s1
            WHERE order_id IN (
                SELECT order_id FROM stg_s1 WHERE status <> 'REFUNDED'
                GROUP BY 1 HAVING COUNT(*) > 1)
            GROUP BY 1 HAVING COUNT(DISTINCT created_at_raw) > 1)) AS n_ids
UNION ALL
SELECT 'business columns (gmv, fee, store, rider, customer ...)',
       (SELECT COUNT(*) FROM (
            SELECT order_id FROM stg_s1
            WHERE order_id IN (
                SELECT order_id FROM stg_s1 WHERE status <> 'REFUNDED'
                GROUP BY 1 HAVING COUNT(*) > 1)
            GROUP BY 1
            HAVING COUNT(DISTINCT customer_id) > 1
                OR COUNT(DISTINCT store_id) > 1
                OR COUNT(DISTINCT rider_id) > 1
                OR COUNT(DISTINCT gmv) > 1
                OR COUNT(DISTINCT discount) > 1
                OR COUNT(DISTINCT delivery_fee) > 1
                OR COUNT(DISTINCT status) > 1)) AS n_ids;
