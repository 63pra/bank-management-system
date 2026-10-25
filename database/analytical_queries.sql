-- =============================================================================
--  Bank Management System — Analytical queries
--
--  Twelve business questions answered in SQL. Each block states the question,
--  names the SQL features it uses, and notes anything an interviewer is likely
--  to ask about. Results and interpretation live in docs/analytics_report.md,
--  which is generated from these exact queries by scripts/run_analytics.py --
--  so the numbers in the write-up cannot drift from the code.
--
--  Run them all:   python scripts/run_analytics.py
--  Or paste any single block into MySQL Workbench.
-- =============================================================================

USE bank_db;


-- =============================================================================
-- Q1. Which branches have the highest total deposits?
--
--     Features: JOIN, conditional aggregation, window function for the share
--     of total, ORDER BY.
--
--     The important part is what this query does NOT do. Joining `accounts` to
--     `transactions` and aggregating both in one pass would multiply each
--     account's balance by its transaction count -- a fan-out that silently
--     inflates SUM() and is one of the most common analyst mistakes. The two
--     measures are aggregated on separate grains inside vw_branch_performance
--     and only then combined.
-- =============================================================================
SELECT
    branch_code,
    branch_name,
    city,
    active_accounts,
    total_deposits,
    total_withdrawals,
    net_cash_flow,
    ROUND(100.0 * total_deposits / SUM(total_deposits) OVER (), 2) AS pct_of_bank_deposits,
    RANK() OVER (ORDER BY total_deposits DESC)                     AS deposit_rank
FROM vw_branch_performance
ORDER BY total_deposits DESC;


-- =============================================================================
-- Q2. Which customers generate the highest transaction value?
--
--     Features: CTE, multi-table JOIN, aggregate functions, RANK() window
--     function, share-of-total window aggregate.
--
--     RANK() rather than ROW_NUMBER(): two customers with the same total should
--     share a position. ROW_NUMBER would break the tie arbitrarily and imply a
--     difference that is not in the data.
-- =============================================================================
WITH customer_volume AS (
    SELECT
        c.customer_id,
        c.customer_code,
        CONCAT_WS(' ', c.first_name, c.last_name) AS customer_name,
        COUNT(t.transaction_id)                   AS txn_count,
        SUM(t.amount)                             AS total_value,
        ROUND(AVG(t.amount), 2)                   AS avg_txn_value,
        MAX(t.txn_date)                           AS last_transaction
    FROM customers c
    JOIN accounts     a ON a.customer_id = c.customer_id
    JOIN transactions t ON t.account_id  = a.account_id
    WHERE t.status = 'SUCCESS'
    GROUP BY c.customer_id, c.customer_code, c.first_name, c.last_name
)
SELECT
    RANK() OVER (ORDER BY total_value DESC) AS rank_position,
    customer_code,
    customer_name,
    txn_count,
    total_value,
    avg_txn_value,
    ROUND(100.0 * total_value / SUM(total_value) OVER (), 2) AS pct_of_total,
    last_transaction
FROM customer_volume
ORDER BY total_value DESC
LIMIT 10;


-- =============================================================================
-- Q3. What is the monthly transaction trend?
--
--     Features: CTE, conditional aggregation, date bucketing, a moving-average
--     window with an explicit ROWS frame, LAG() for month-on-month growth.
--
--     Two deliberate choices:
--       * the WHERE clause filters on a raw column range, not YEAR(txn_date),
--         so the predicate stays sargable and idx_txn_date can be used;
--       * the moving average uses ROWS BETWEEN 2 PRECEDING AND CURRENT ROW.
--         The default frame is RANGE ... UNBOUNDED PRECEDING, which would give
--         a cumulative average, not a 3-month one. Getting that wrong is a
--         classic silent bug.
-- =============================================================================
WITH monthly AS (
    SELECT
        CONCAT(YEAR(txn_date), '-', LPAD(MONTH(txn_date), 2, '0'))          AS month,
        COUNT(*)                                                            AS txn_count,
        SUM(amount)                                                         AS total_value,
        SUM(CASE WHEN txn_type = 'DEPOSIT'    THEN amount ELSE 0 END)       AS deposits,
        SUM(CASE WHEN txn_type = 'WITHDRAWAL' THEN amount ELSE 0 END)       AS withdrawals,
        COUNT(DISTINCT account_id)                                          AS active_accounts
    FROM transactions
    WHERE status = 'SUCCESS'
      AND txn_date >= (SELECT MAX(txn_date) FROM transactions) - INTERVAL 12 MONTH
    GROUP BY CONCAT(YEAR(txn_date), '-', LPAD(MONTH(txn_date), 2, '0'))
)
SELECT
    month,
    txn_count,
    deposits,
    withdrawals,
    deposits - withdrawals AS net_flow,
    active_accounts,
    ROUND(AVG(txn_count) OVER (ORDER BY month
              ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 0)        AS txn_count_3mo_avg,
    LAG(txn_count) OVER (ORDER BY month)                           AS prev_month_count,
    ROUND(100.0 * (txn_count - LAG(txn_count) OVER (ORDER BY month))
          / NULLIF(LAG(txn_count) OVER (ORDER BY month), 0), 1)    AS mom_growth_pct
FROM monthly
ORDER BY month;


-- =============================================================================
-- Q4. Which account types have the highest average balance?
--
--     Features: LEFT JOIN, GROUP BY, aggregate functions, window aggregate for
--     the share of the book.
--
--     LEFT JOIN, not JOIN: a newly launched product with zero accounts should
--     still appear in the report as a zero, not vanish from it.
-- =============================================================================
SELECT
    at.type_code,
    at.type_name,
    at.min_balance,
    at.interest_rate,
    COUNT(a.account_id)                                            AS account_count,
    COALESCE(SUM(a.status = 'ACTIVE'), 0)                          AS active_accounts,
    ROUND(COALESCE(AVG(a.balance), 0), 2)                          AS avg_balance,
    COALESCE(SUM(a.balance), 0)                                    AS total_balance,
    COALESCE(MAX(a.balance), 0)                                    AS largest_balance,
    ROUND(100.0 * COUNT(a.account_id)
          / NULLIF(SUM(COUNT(a.account_id)) OVER (), 0), 2)        AS pct_of_accounts
FROM account_types at
LEFT JOIN accounts a ON a.account_type_id = at.account_type_id
GROUP BY at.account_type_id, at.type_code, at.type_name, at.min_balance, at.interest_rate
ORDER BY avg_balance DESC;


-- =============================================================================
-- Q5. What percentage of customers are active?
--
--     Features: conditional aggregation, CASE, ratio-to-total.
--
--     One pass with SUM(CASE ...) rather than several COUNT queries UNIONed:
--     the table is read once and every measure falls out of the same scan.
-- =============================================================================
SELECT
    COUNT(*)                                                              AS total_customers,
    SUM(status = 'ACTIVE')                                                AS active,
    SUM(status = 'INACTIVE')                                              AS inactive,
    SUM(status = 'CLOSED')                                                AS closed,
    ROUND(100.0 * SUM(status = 'ACTIVE') / COUNT(*), 2)                   AS pct_active,
    SUM(kyc_status = 'VERIFIED')                                          AS kyc_verified,
    ROUND(100.0 * SUM(kyc_status = 'VERIFIED') / COUNT(*), 2)             AS pct_kyc_verified,
    SUM(status = 'ACTIVE' AND kyc_status = 'VERIFIED')                    AS active_and_verified
FROM customers;


-- =============================================================================
-- Q6. Which customers hold the highest balances?
--
--     Features: view, DENSE_RANK(), running cumulative total.
--
--     DENSE_RANK here (not RANK): for a "top balances" league table we want
--     1,2,3 with no gaps after a tie. The cumulative window shows how
--     concentrated the deposit base is -- a real risk question, because a bank
--     whose funding is dominated by a handful of depositors is fragile.
-- =============================================================================
SELECT
    DENSE_RANK() OVER (ORDER BY current_balance DESC) AS balance_rank,
    customer_code,
    customer_name,
    account_number,
    account_type,
    current_balance,
    branch_name,
    SUM(current_balance) OVER (ORDER BY current_balance DESC
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_balance
FROM vw_customer_account_summary
WHERE account_status = 'ACTIVE'
ORDER BY current_balance DESC
LIMIT 10;


-- =============================================================================
-- Q7. What is the average transaction amount by type, and how does each
--     channel contribute?
--
--     Features: GROUP BY with ROLLUP, conditional aggregation, GROUPING().
--
--     WITH ROLLUP adds the grand-total row for free instead of running a second
--     query and UNIONing it. GROUPING() is how you tell that synthetic total
--     row apart from a real one whose key happens to be NULL.
-- =============================================================================
SELECT
    IF(GROUPING(txn_type), 'ALL TYPES', txn_type)                  AS txn_type,
    COUNT(*)                                                       AS txn_count,
    SUM(amount)                                                    AS total_amount,
    ROUND(AVG(amount), 2)                                          AS avg_amount,
    MIN(amount)                                                    AS min_amount,
    MAX(amount)                                                    AS max_amount,
    SUM(CASE WHEN channel = 'ATM'    THEN amount ELSE 0 END)       AS via_atm,
    SUM(CASE WHEN channel = 'ONLINE' THEN amount ELSE 0 END)       AS via_online,
    SUM(CASE WHEN channel = 'UPI'    THEN amount ELSE 0 END)       AS via_upi,
    SUM(CASE WHEN channel = 'BRANCH' THEN amount ELSE 0 END)       AS via_branch
FROM transactions
WHERE status = 'SUCCESS'
GROUP BY txn_type WITH ROLLUP;


-- =============================================================================
-- Q8. Which customers have never made a withdrawal?
--
--     Features: NOT EXISTS correlated subquery, GROUP BY, HAVING.
--
--     NOT EXISTS, never NOT IN. If the subquery can produce a single NULL, a
--     NOT IN predicate evaluates to UNKNOWN for every row and the query
--     silently returns nothing at all. It is one of the nastiest bugs in SQL
--     precisely because it fails quietly rather than erroring.
--
--     Business use: these are deposit-only relationships -- stable funding, and
--     an obvious list for a fixed-deposit or investment-product campaign.
-- =============================================================================
SELECT
    c.customer_code,
    CONCAT_WS(' ', c.first_name, c.last_name) AS customer_name,
    c.city,
    COUNT(a.account_id)                       AS account_count,
    SUM(a.balance)                            AS total_balance,
    MIN(a.opened_date)                        AS customer_since
FROM customers c
JOIN accounts a ON a.customer_id = c.customer_id
WHERE c.status = 'ACTIVE'
  AND NOT EXISTS (
        SELECT 1
        FROM transactions t
        WHERE t.account_id = a.account_id
          AND t.txn_type IN ('WITHDRAWAL', 'TRANSFER_OUT'))
GROUP BY c.customer_id, c.customer_code, c.first_name, c.last_name, c.city
HAVING total_balance > 0
ORDER BY total_balance DESC
LIMIT 20;


-- =============================================================================
-- Q9. Which accounts show unusually high transaction activity?
--
--     Features: two CTEs, CROSS JOIN to broadcast a scalar, STDDEV_POP,
--     statistical thresholding.
--
--     A simple "top 10 by count" would just list the biggest accounts. Scoring
--     each account against the population mean and standard deviation instead
--     answers the useful question -- who is anomalous -- which is the shape of
--     a real AML / fraud triage query.
--
--     The CROSS JOIN is intentional: `stats` is exactly one row, so crossing it
--     against every account is how you attach a scalar to each row without a
--     correlated subquery that would re-run per row.
-- =============================================================================
WITH activity AS (
    SELECT
        a.account_id,
        a.account_number,
        CONCAT_WS(' ', c.first_name, c.last_name) AS customer_name,
        COUNT(t.transaction_id)                   AS txn_count,
        SUM(t.amount)                             AS total_value
    FROM accounts a
    JOIN customers    c ON c.customer_id = a.customer_id
    JOIN transactions t ON t.account_id  = a.account_id
    WHERE t.status = 'SUCCESS'
    GROUP BY a.account_id, a.account_number, c.first_name, c.last_name
),
stats AS (
    SELECT AVG(txn_count) AS mean_count, STDDEV_POP(txn_count) AS sd_count
    FROM activity
)
SELECT
    a.account_number,
    a.customer_name,
    a.txn_count,
    a.total_value,
    ROUND(s.mean_count, 1)                                              AS population_mean,
    ROUND((a.txn_count - s.mean_count) / NULLIF(s.sd_count, 0), 2)      AS std_devs_above_mean
FROM activity a
CROSS JOIN stats s
WHERE a.txn_count > s.mean_count + 2 * s.sd_count
ORDER BY a.txn_count DESC
LIMIT 15;


-- =============================================================================
-- Q10. What is monthly customer acquisition, and how is the base compounding?
--
--      Features: date bucketing, cumulative SUM() window, LAG() growth rate.
--
--      The cumulative window uses the default frame here on purpose: an
--      unbounded preceding running total IS what "customers to date" means.
-- =============================================================================
SELECT
    CONCAT(YEAR(created_at), '-', LPAD(MONTH(created_at), 2, '0'))     AS month,
    COUNT(*)                                                           AS new_customers,
    SUM(COUNT(*)) OVER (ORDER BY CONCAT(YEAR(created_at), '-',
                                        LPAD(MONTH(created_at), 2, '0')))
                                                                       AS cumulative_customers,
    SUM(kyc_status = 'VERIFIED')                                       AS kyc_verified,
    ROUND(100.0 * SUM(kyc_status = 'VERIFIED') / COUNT(*), 1)          AS pct_verified
FROM customers
GROUP BY CONCAT(YEAR(created_at), '-', LPAD(MONTH(created_at), 2, '0'))
ORDER BY month;


-- =============================================================================
-- Q11. Deposit vs withdrawal behaviour per customer segment (balance bands).
--
--      Features: CASE-built segments, subquery in FROM, HAVING, ordering by a
--      derived column.
--
--      Segmenting on a CASE expression is how an analyst turns a continuous
--      measure into something a business audience can act on. The bands are
--      stated explicitly rather than using NTILE so that they stay comparable
--      between runs -- NTILE would re-cut the boundaries as the data changes.
--
--      THE FAN-OUT TRAP -- this query was written wrong first, and the wrong
--      version is worth knowing. The obvious form is:
--
--          FROM customers c
--          JOIN accounts a          ON a.customer_id = c.customer_id
--          LEFT JOIN transactions t ON t.account_id  = a.account_id
--          GROUP BY c.customer_id
--          -- SUM(a.balance), COUNT(DISTINCT t.transaction_id)
--
--      Joining `transactions` multiplies each account row by its transaction
--      count, so SUM(a.balance) adds the same balance hundreds of times. It
--      reported an average customer balance of Rs 18.5 CRORE against a real
--      figure near Rs 6 lakh -- a 300x overstatement, from a query that runs
--      without error and returns plausible-looking rows.
--
--      COUNT(DISTINCT ...) protects the count but does nothing for the SUM.
--      The fix is to aggregate each measure at its own grain FIRST and join the
--      two summaries, which is what the query below does. If you take one
--      thing from this file, take this.
-- =============================================================================
SELECT
    segment,
    COUNT(*)                          AS customers,
    ROUND(AVG(total_balance), 2)      AS avg_balance,
    SUM(total_balance)                AS segment_balance,
    ROUND(AVG(txn_count), 1)          AS avg_transactions,
    ROUND(100.0 * SUM(total_balance) / SUM(SUM(total_balance)) OVER (), 2)
                                      AS pct_of_deposits
FROM (
    SELECT
        c.customer_id,
        bal.total_balance,
        COALESCE(act.txn_count, 0) AS txn_count,
        CASE
            WHEN bal.total_balance >= 1000000 THEN 'A. 10L+'
            WHEN bal.total_balance >=  500000 THEN 'B. 5L-10L'
            WHEN bal.total_balance >=  100000 THEN 'C. 1L-5L'
            WHEN bal.total_balance >=   10000 THEN 'D. 10K-1L'
            ELSE                                   'E. under 10K'
        END                        AS segment
    FROM customers c
    JOIN (
            SELECT customer_id, SUM(balance) AS total_balance
            FROM accounts
            GROUP BY customer_id
         ) bal ON bal.customer_id = c.customer_id
    LEFT JOIN (
            SELECT a.customer_id, COUNT(*) AS txn_count
            FROM transactions t
            JOIN accounts a ON a.account_id = t.account_id
            WHERE t.status = 'SUCCESS'
            GROUP BY a.customer_id
         ) act ON act.customer_id = c.customer_id
) banded
GROUP BY segment
ORDER BY segment;


-- =============================================================================
-- Q12. Ledger integrity: does every stored balance match its transaction
--      history, and does every transfer have exactly two legs?
--
--      Features: derived table aggregation, HAVING, UNION ALL of two checks.
--
--      This is the query that turns "my transfers are atomic" from a claim into
--      evidence. Both counts must be 0. If either is not, a partial write
--      survived somewhere and the rest of the reporting cannot be trusted.
-- =============================================================================
SELECT 'accounts whose balance disagrees with the ledger' AS integrity_check,
       COUNT(*) AS failures
FROM vw_account_balance_check
WHERE discrepancy <> 0

UNION ALL

SELECT 'transfers without exactly two ledger legs', COUNT(*)
FROM (
    SELECT transfer_id
    FROM transactions
    WHERE transfer_id IS NOT NULL
    GROUP BY transfer_id
    HAVING COUNT(*) <> 2
) bad_transfers

UNION ALL

SELECT 'transfer legs whose amounts do not cancel', COUNT(*)
FROM (
    SELECT transfer_id
    FROM transactions
    WHERE transfer_id IS NOT NULL
    GROUP BY transfer_id
    HAVING SUM(CASE WHEN txn_type = 'TRANSFER_IN' THEN amount ELSE -amount END) <> 0
) unbalanced

UNION ALL

SELECT 'completed transfers still marked PENDING', COUNT(*)
FROM transfers
WHERE status = 'PENDING';
