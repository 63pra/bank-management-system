USE bank_db;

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
