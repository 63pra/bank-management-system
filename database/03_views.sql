-- =============================================================================
--  Bank Management System — Views
--  Run AFTER 01_schema.sql (order relative to 02_indexes.sql does not matter).
--
--  A view here is worth creating when it (a) removes a multi-table join that
--  several different callers would otherwise repeat and get subtly wrong, or
--  (b) gives a non-developer a sensible thing to SELECT from in Workbench.
--  A view that just renames one table is decoration, and there are none of those.
--
--  None of these views expose employees.password_hash. That is deliberate:
--  a view is also an access-control surface.
-- =============================================================================

USE bank_db;


-- =============================================================================
-- 1. vw_customer_account_summary
--
--    Why: the accounts list page, the customer detail page, the account search
--    box and half the analytical queries all need the same four-table join
--    (accounts → customers → branches → account_types). Repeating it invites
--    someone to forget a join condition and produce a cartesian product.
--
--    Also the natural place to derive full_name, which is deliberately NOT
--    stored on customers (it would be a transitive dependency — see §5 of
--    docs/database_design.md).
-- =============================================================================
CREATE OR REPLACE VIEW vw_customer_account_summary AS
SELECT
    c.customer_id,
    c.customer_code,
    CONCAT_WS(' ', c.first_name, c.last_name)          AS customer_name,
    c.email,
    c.phone,
    c.kyc_status,
    c.status                                            AS customer_status,
    a.account_id,
    a.account_number,
    at.type_code                                        AS account_type,
    at.type_name                                        AS account_type_name,
    at.min_balance,
    at.interest_rate,
    a.balance                                           AS current_balance,
    a.status                                            AS account_status,
    a.opened_date,
    -- how far above the product's floor this account is sitting
    (a.balance - at.min_balance)                        AS balance_above_minimum,
    b.branch_id,
    b.branch_code,
    b.branch_name,
    b.city                                              AS branch_city,
    b.ifsc_code
FROM accounts       a
JOIN customers      c  ON c.customer_id     = a.customer_id
JOIN account_types  at ON at.account_type_id = a.account_type_id
JOIN branches       b  ON b.branch_id       = a.branch_id;


-- =============================================================================
-- 2. vw_transaction_summary
--
--    Why: the transaction history screen and every statement/export needs
--    account number + customer name next to each ledger row, which is a
--    three-table join away from `transactions`. Doing it once here keeps the
--    ledger table itself narrow (no denormalised customer_name column — that
--    would be a two-hop transitive dependency).
--
--    `signed_amount` is the useful derived column: the ledger stores amount as
--    always-positive with direction in txn_type, so the sign has to be applied
--    somewhere. Doing it in the view means no caller can get it backwards.
-- =============================================================================
CREATE OR REPLACE VIEW vw_transaction_summary AS
SELECT
    t.transaction_id,
    t.reference_no,
    t.account_id,
    a.account_number,
    c.customer_id,
    CONCAT_WS(' ', c.first_name, c.last_name)          AS customer_name,
    b.branch_name,
    t.txn_type,
    CASE
        WHEN t.txn_type IN ('DEPOSIT', 'TRANSFER_IN')   THEN 'CREDIT'
        ELSE 'DEBIT'
    END                                                 AS direction,
    t.amount,
    CASE
        WHEN t.txn_type IN ('DEPOSIT', 'TRANSFER_IN')   THEN  t.amount
        ELSE -t.amount
    END                                                 AS signed_amount,
    t.balance_after,
    t.channel,
    t.status,
    t.description,
    t.counterparty_account_id,
    ca.account_number                                   AS counterparty_account_number,
    t.transfer_id,
    e.employee_code                                     AS performed_by,
    t.txn_date
FROM transactions   t
JOIN accounts       a  ON a.account_id  = t.account_id
JOIN customers      c  ON c.customer_id = a.customer_id
JOIN branches       b  ON b.branch_id   = a.branch_id
LEFT JOIN accounts  ca ON ca.account_id = t.counterparty_account_id
LEFT JOIN employees e  ON e.employee_id = t.performed_by_employee_id;


-- =============================================================================
-- 3. vw_branch_performance
--
--    Why: backs the Reports page and the "which branches have the highest total
--    deposits" business question.
--
--    Note the two DERIVED TABLES rather than a single join. Joining `accounts`
--    and `transactions` directly and then aggregating would multiply each
--    account's balance by its transaction count — the classic fan-out bug that
--    silently inflates SUM(). Aggregating each side separately first, then
--    joining on branch_id, is the correct pattern.
-- =============================================================================
CREATE OR REPLACE VIEW vw_branch_performance AS
SELECT
    b.branch_id,
    b.branch_code,
    b.branch_name,
    b.city,
    b.state,
    COALESCE(acc.total_accounts, 0)         AS total_accounts,
    COALESCE(acc.active_accounts, 0)        AS active_accounts,
    COALESCE(acc.total_customers, 0)        AS total_customers,
    COALESCE(acc.total_balance, 0.00)       AS total_balance,
    COALESCE(acc.avg_balance, 0.00)         AS avg_balance,
    COALESCE(txn.transaction_count, 0)      AS transaction_count,
    COALESCE(txn.total_deposits, 0.00)      AS total_deposits,
    COALESCE(txn.total_withdrawals, 0.00)   AS total_withdrawals,
    COALESCE(txn.total_deposits, 0.00)
        - COALESCE(txn.total_withdrawals, 0.00) AS net_cash_flow
FROM branches b
LEFT JOIN (
        SELECT
            branch_id,
            COUNT(*)                                              AS total_accounts,
            SUM(status = 'ACTIVE')                                AS active_accounts,
            COUNT(DISTINCT customer_id)                           AS total_customers,
            SUM(balance)                                          AS total_balance,
            ROUND(AVG(balance), 2)                                AS avg_balance
        FROM accounts
        GROUP BY branch_id
     ) acc ON acc.branch_id = b.branch_id
LEFT JOIN (
        SELECT
            a.branch_id,
            COUNT(*)                                              AS transaction_count,
            SUM(CASE WHEN t.txn_type = 'DEPOSIT'    THEN t.amount ELSE 0 END) AS total_deposits,
            SUM(CASE WHEN t.txn_type = 'WITHDRAWAL' THEN t.amount ELSE 0 END) AS total_withdrawals
        FROM transactions t
        JOIN accounts a ON a.account_id = t.account_id
        WHERE t.status = 'SUCCESS'
        GROUP BY a.branch_id
     ) txn ON txn.branch_id = b.branch_id;


-- =============================================================================
-- 4. vw_daily_transaction_stats
--
--    Why: backs the dashboard trend chart and the monthly-volume queries, which
--    would otherwise each re-derive the same conditional aggregation.
--
--    Conditional aggregation (SUM(CASE WHEN ...)) rather than four separate
--    queries UNIONed: one pass over the index, four measures out.
-- =============================================================================
CREATE OR REPLACE VIEW vw_daily_transaction_stats AS
SELECT
    DATE(t.txn_date)                                                     AS txn_day,
    COUNT(*)                                                             AS txn_count,
    SUM(t.amount)                                                        AS total_amount,
    ROUND(AVG(t.amount), 2)                                              AS avg_amount,
    SUM(t.txn_type = 'DEPOSIT')                                          AS deposit_count,
    SUM(CASE WHEN t.txn_type = 'DEPOSIT'       THEN t.amount ELSE 0 END) AS deposit_amount,
    SUM(t.txn_type = 'WITHDRAWAL')                                       AS withdrawal_count,
    SUM(CASE WHEN t.txn_type = 'WITHDRAWAL'    THEN t.amount ELSE 0 END) AS withdrawal_amount,
    SUM(t.txn_type = 'TRANSFER_OUT')                                     AS transfer_count,
    SUM(CASE WHEN t.txn_type = 'TRANSFER_OUT'  THEN t.amount ELSE 0 END) AS transfer_amount,
    COUNT(DISTINCT t.account_id)                                         AS active_accounts
FROM transactions t
WHERE t.status = 'SUCCESS'
GROUP BY DATE(t.txn_date);


-- =============================================================================
-- 5. vw_account_balance_check   — a reconciliation view, not a reporting one
--
--    Why: this is the integrity proof. For every account it recomputes the
--    balance from the ledger (credits − debits) and compares it against the
--    stored accounts.balance. Any row where `discrepancy <> 0` means a bug in a
--    stored procedure or a partial write survived — which should be impossible
--    given the transaction handling, and this view is how that claim is tested
--    rather than asserted. Phase 9 asserts it returns zero rows.
-- =============================================================================
CREATE OR REPLACE VIEW vw_account_balance_check AS
SELECT
    a.account_id,
    a.account_number,
    a.balance                                            AS stored_balance,
    COALESCE(led.ledger_balance, 0.00)                   AS ledger_balance,
    a.balance - COALESCE(led.ledger_balance, 0.00)       AS discrepancy,
    COALESCE(led.txn_count, 0)                           AS txn_count
FROM accounts a
LEFT JOIN (
        SELECT
            account_id,
            COUNT(*) AS txn_count,
            SUM(CASE WHEN txn_type IN ('DEPOSIT','TRANSFER_IN')
                     THEN amount ELSE -amount END) AS ledger_balance
        FROM transactions
        WHERE status = 'SUCCESS'
        GROUP BY account_id
     ) led ON led.account_id = a.account_id;


SELECT 'Views created.' AS status, COUNT(*) AS view_count
FROM information_schema.VIEWS
WHERE TABLE_SCHEMA = 'bank_db';
