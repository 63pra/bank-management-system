from __future__ import annotations

from app.database import db
from app.utils import validators as v


def dashboard() -> dict:
    totals = db.query_one("""
        SELECT
            (SELECT COUNT(*) FROM customers WHERE status = 'ACTIVE')        AS active_customers,
            (SELECT COUNT(*) FROM customers)                                AS total_customers,
            (SELECT COUNT(*) FROM accounts  WHERE status = 'ACTIVE')        AS active_accounts,
            (SELECT COUNT(*) FROM accounts)                                 AS total_accounts,
            (SELECT COALESCE(SUM(balance), 0) FROM accounts)                AS total_holdings,
            (SELECT COUNT(*) FROM branches WHERE is_active)                 AS branches
    """)

    flows = db.query_one("""
        SELECT
            SUM(CASE WHEN txn_type = 'DEPOSIT'    THEN amount ELSE 0 END) AS total_deposits,
            SUM(CASE WHEN txn_type = 'WITHDRAWAL' THEN amount ELSE 0 END) AS total_withdrawals,
            SUM(txn_type = 'DEPOSIT')                                     AS deposit_count,
            SUM(txn_type = 'WITHDRAWAL')                                  AS withdrawal_count,
            COUNT(*)                                                      AS transaction_count
        FROM transactions WHERE status = 'SUCCESS'
    """)

    return {**totals, **flows}


def monthly_trend(months: int = 12) -> list[dict]:
    months = min(v.as_int(months, "months"), 36)
    return db.query("""
        WITH monthly AS (
            SELECT CONCAT(YEAR(txn_date), '-', LPAD(MONTH(txn_date), 2, '0'))                            AS month,
                   SUM(CASE WHEN txn_type = 'DEPOSIT'    THEN amount ELSE 0 END) AS deposits,
                   SUM(CASE WHEN txn_type = 'WITHDRAWAL' THEN amount ELSE 0 END) AS withdrawals,
                   COUNT(*)                                                    AS txn_count,
                   COUNT(DISTINCT account_id)                                  AS active_accounts
              FROM transactions
             WHERE status = 'SUCCESS'
               AND txn_date >= (SELECT MAX(txn_date) FROM transactions) - INTERVAL %s MONTH
             GROUP BY CONCAT(YEAR(txn_date), '-', LPAD(MONTH(txn_date), 2, '0'))
        )
        SELECT month, deposits, withdrawals,
               deposits - withdrawals AS net_flow,
               txn_count, active_accounts,
               ROUND(AVG(txn_count) OVER (ORDER BY month
                        ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 0) AS txn_count_3mo_avg
          FROM monthly
         ORDER BY month
    """, (months,))


def top_customers(limit: int = 10) -> list[dict]:
    limit = min(v.as_int(limit, "limit"), 100)
    return db.query("""
        WITH customer_volume AS (
            SELECT c.customer_id, c.customer_code,
                   CONCAT_WS(' ', c.first_name, c.last_name) AS customer_name,
                   COUNT(t.transaction_id)                   AS txn_count,
                   SUM(t.amount)                             AS total_value,
                   ROUND(AVG(t.amount), 2)                   AS avg_value,
                   MAX(t.txn_date)                           AS last_txn
              FROM customers c
              JOIN accounts a     ON a.customer_id = c.customer_id
              JOIN transactions t ON t.account_id  = a.account_id
             WHERE t.status = 'SUCCESS'
             GROUP BY c.customer_id, c.customer_code, c.first_name, c.last_name
        )
        SELECT RANK() OVER (ORDER BY total_value DESC) AS rank_position,
               customer_id, customer_code, customer_name,
               txn_count, total_value, avg_value, last_txn,
               ROUND(100.0 * total_value / SUM(total_value) OVER (), 2) AS pct_of_total
          FROM customer_volume
         ORDER BY total_value DESC
         LIMIT %s
    """, (limit,))


def branch_performance() -> list[dict]:
    return db.query("""
        SELECT branch_id, branch_code, branch_name, city,
               total_accounts, active_accounts, total_customers,
               total_balance, avg_balance, transaction_count,
               total_deposits, total_withdrawals, net_cash_flow,
               ROUND(100.0 * total_deposits
                     / NULLIF(SUM(total_deposits) OVER (), 0), 2) AS pct_of_deposits
          FROM vw_branch_performance
         ORDER BY total_deposits DESC
    """)


def account_type_distribution() -> list[dict]:
    return db.query("""
        SELECT at.type_code, at.type_name,
               COUNT(a.account_id)                        AS account_count,
               SUM(a.status = 'ACTIVE')                   AS active_count,
               COALESCE(SUM(a.balance), 0)                AS total_balance,
               ROUND(COALESCE(AVG(a.balance), 0), 2)      AS avg_balance,
               COALESCE(MAX(a.balance), 0)                AS max_balance,
               ROUND(100.0 * COUNT(a.account_id)
                     / NULLIF(SUM(COUNT(a.account_id)) OVER (), 0), 2) AS pct_of_accounts
          FROM account_types at
          LEFT JOIN accounts a ON a.account_type_id = at.account_type_id
         GROUP BY at.account_type_id, at.type_code, at.type_name
         ORDER BY account_count DESC
    """)


def transaction_type_summary() -> list[dict]:
    return db.query("""
        SELECT txn_type,
               COUNT(*)                AS txn_count,
               SUM(amount)             AS total_amount,
               ROUND(AVG(amount), 2)   AS avg_amount,
               MIN(amount)             AS min_amount,
               MAX(amount)             AS max_amount
          FROM transactions
         WHERE status = 'SUCCESS'
         GROUP BY txn_type
         ORDER BY total_amount DESC
    """)


def customer_acquisition(months: int = 12) -> list[dict]:
    months = min(v.as_int(months, "months"), 36)
    return db.query("""
        SELECT CONCAT(YEAR(created_at), '-', LPAD(MONTH(created_at), 2, '0')) AS month,
               COUNT(*)                          AS new_customers,
               SUM(COUNT(*)) OVER (ORDER BY CONCAT(YEAR(created_at), '-', LPAD(MONTH(created_at), 2, '0')))
                                                 AS cumulative_customers
          FROM customers
         WHERE created_at >= (SELECT MAX(created_at) FROM customers) - INTERVAL %s MONTH
         GROUP BY CONCAT(YEAR(created_at), '-', LPAD(MONTH(created_at), 2, '0'))
         ORDER BY month
    """, (months,))


def top_balances(limit: int = 10) -> list[dict]:
    limit = min(v.as_int(limit, "limit"), 100)
    return db.query("""
        SELECT customer_name, customer_code, account_number, account_type,
               current_balance, branch_name,
               DENSE_RANK() OVER (ORDER BY current_balance DESC) AS balance_rank
          FROM vw_customer_account_summary
         WHERE account_status = 'ACTIVE'
         ORDER BY current_balance DESC
         LIMIT %s
    """, (limit,))


def dormant_customers() -> list[dict]:
    return db.query("""
        SELECT c.customer_id, c.customer_code,
               CONCAT_WS(' ', c.first_name, c.last_name) AS customer_name,
               COUNT(a.account_id)          AS account_count,
               COALESCE(SUM(a.balance), 0)  AS total_balance
          FROM customers c
          JOIN accounts a ON a.customer_id = c.customer_id
         WHERE NOT EXISTS (
                   SELECT 1 FROM transactions t
                    WHERE t.account_id = a.account_id
                      AND t.txn_type IN ('WITHDRAWAL', 'TRANSFER_OUT'))
         GROUP BY c.customer_id, c.customer_code, c.first_name, c.last_name
         ORDER BY total_balance DESC
         LIMIT 50
    """)


def high_activity_accounts() -> list[dict]:
    return db.query("""
        WITH activity AS (
            SELECT a.account_id, a.account_number,
                   CONCAT_WS(' ', c.first_name, c.last_name) AS customer_name,
                   COUNT(t.transaction_id) AS txn_count,
                   SUM(t.amount)           AS total_value
              FROM accounts a
              JOIN customers c    ON c.customer_id = a.customer_id
              JOIN transactions t ON t.account_id  = a.account_id
             WHERE t.status = 'SUCCESS'
             GROUP BY a.account_id, a.account_number, c.first_name, c.last_name
        ), stats AS (
            SELECT AVG(txn_count) AS mean_count, STDDEV_POP(txn_count) AS sd_count
              FROM activity
        )
        SELECT a.account_id, a.account_number, a.customer_name,
               a.txn_count, a.total_value,
               ROUND(s.mean_count, 1) AS avg_txn_count,
               ROUND((a.txn_count - s.mean_count) / NULLIF(s.sd_count, 0), 2)
                                      AS std_devs_above_mean
          FROM activity a CROSS JOIN stats s
         WHERE a.txn_count > s.mean_count + 2 * s.sd_count
         ORDER BY a.txn_count DESC
         LIMIT 25
    """)


def kyc_breakdown() -> list[dict]:
    return db.query("""
        SELECT kyc_status, status,
               COUNT(*) AS customer_count,
               ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct
          FROM customers
         GROUP BY kyc_status, status
         ORDER BY customer_count DESC
    """)
