-- =============================================================================
--  Bank Management System — Deliberate secondary indexes
--
--  Run AFTER 01_schema.sql.
--
--  IMPORTANT for Phase 8: this file is the "after" state. The baseline used for
--  benchmarking is the schema WITHOUT this file — i.e. primary keys, UNIQUE
--  constraints, and the single-column indexes InnoDB creates automatically for
--  every foreign key. `scripts/setup_db.py --no-indexes` reproduces that
--  baseline so the before/after measurements in docs/performance_analysis.md
--  are honest.
--
--  What InnoDB already gave us for free (verified with information_schema):
--     accounts      : customer_id, branch_id, account_type_id   (FK indexes)
--     transactions  : account_id, counterparty_account_id,
--                     transfer_id, performed_by_employee_id     (FK indexes)
--     transfers     : from_account_id, to_account_id,
--                     initiated_by_employee_id                  (FK indexes)
--     beneficiaries : none extra — the FK on customer_id reuses the leftmost
--                     prefix of UNIQUE(customer_id, beneficiary_account_number)
--
--  So several "obvious" indexes are already present. Adding them again would be
--  pure write overhead. Each index below either (a) does something the FK index
--  cannot, or (b) SUPERSEDES an FK index by leading with the same column — in
--  which case InnoDB adopts the new composite for the constraint and discards
--  the auto-created single-column one by itself (see the note at line ~46).
-- =============================================================================

USE bank_db;


-- =============================================================================
--  transactions — the hot table (~50k rows, every read path touches it)
-- =============================================================================

-- (1) THE critical one: account statement, newest first.
--     Query: SELECT ... FROM transactions WHERE account_id = ?
--            ORDER BY txn_date DESC LIMIT 20
--     The FK index on account_id alone finds the rows but leaves MySQL to
--     `Using filesort` on the result. A composite index with the sort column
--     second means the index is already in the required order — the sort
--     disappears and LIMIT 20 stops after 20 index entries.
--     MySQL 8 supports genuinely DESCending index columns (8.0+ only; in 5.7
--     the DESC keyword was parsed and silently ignored).
CREATE INDEX idx_txn_account_date ON transactions (account_id, txn_date DESC);

-- No DROP is needed for the FK's own index on account_id. Verified empirically
-- on MySQL 8.0.46: creating an index whose LEFTMOST column is the foreign-key
-- column makes InnoDB adopt it for the constraint and remove the auto-created
-- one (`fk_txn_account` is gone from SHOW INDEX after the statement above).
-- An explicit `ALTER TABLE transactions DROP INDEX fk_txn_account` fails with
-- error 1091 "check that column/key exists" — the index is already gone.
-- Same effect applies to every composite below that leads with an FK column.

-- (2) Date-range analytics across ALL accounts: monthly volume, daily trend.
--     Not served by (1) — a composite index cannot skip its leading column.
CREATE INDEX idx_txn_date ON transactions (txn_date);

-- (3) Deposit-vs-withdrawal trend, average amount by type, type+period reports.
--     Equality on txn_type first, range on txn_date second.
CREATE INDEX idx_txn_type_date ON transactions (txn_type, txn_date);

-- (4) The filtered-history API path:
--     "account 41's WITHDRAWALs between two dates".
--     Equality columns (account_id, txn_type) then the range column.
--     Overlaps (1) on its leading column; kept because the filtered path is a
--     real API endpoint and (1) cannot answer it without scanning the account's
--     whole history. Phase 8 measures whether it earns its write cost.
CREATE INDEX idx_txn_acct_type_date ON transactions (account_id, txn_type, txn_date);


-- =============================================================================
--  accounts
--  Each composite is a superset of the FK index it replaces: same leading
--  column, plus the status filter that almost every real query adds.
-- =============================================================================

CREATE INDEX idx_acct_customer_status ON accounts (customer_id, status);
CREATE INDEX idx_acct_branch_status ON accounts (branch_id, status);

CREATE INDEX idx_acct_type_status ON accounts (account_type_id, status);


-- =============================================================================
--  customers
-- =============================================================================

-- KYC work queue + the "what % of customers are active" report.
-- Note both columns are low-cardinality (3 values each). Neither would be worth
-- indexing alone — the optimiser would correctly ignore it and scan. Together
-- they are selective enough to be useful, and narrow enough to be a covering
-- index for COUNT(*) GROUP BY queries.
CREATE INDEX idx_cust_status_kyc ON customers (status, kyc_status);

-- Monthly customer acquisition (GROUP BY month over a date range).
CREATE INDEX idx_cust_created ON customers (created_at);

-- Customer search by name prefix: WHERE last_name LIKE 'Sha%'.
-- Works only for a trailing wildcard; 'Sha%' can seek, '%sha%' cannot.
CREATE INDEX idx_cust_name ON customers (last_name, first_name);


-- =============================================================================
--  transfers
-- =============================================================================

CREATE INDEX idx_transfer_from_date ON transfers (from_account_id, initiated_at);

CREATE INDEX idx_transfer_to_date ON transfers (to_account_id, initiated_at);

CREATE INDEX idx_transfer_status_date ON transfers (status, initiated_at);


-- =============================================================================
--  audit_logs
--  "show me everything that happened to account 41, in order"
-- =============================================================================
CREATE INDEX idx_audit_table_record ON audit_logs (table_name, record_id, changed_at);


-- =============================================================================
--  Indexes deliberately NOT created — the reasoning matters as much as the
--  indexes themselves:
--
--   * transactions.amount        — aggregated, never filtered on; poor selectivity.
--   * accounts.balance           — rewritten on every single transaction, so the
--                                  index would churn constantly; the "top N by
--                                  balance" queries sort a ~800-row table anyway.
--   * any single low-cardinality column (status, gender, kyc_status) — with 3–4
--                                  distinct values the optimiser will pick a
--                                  full scan regardless. They appear only as the
--                                  TRAILING part of a composite.
--   * FULLTEXT on customer names — LIKE 'prefix%' against idx_cust_name is
--                                  sufficient at 600 rows. A production system
--                                  with millions of customers would need one.
-- =============================================================================

SELECT 'Indexes applied.' AS status,
       COUNT(DISTINCT TABLE_NAME, INDEX_NAME) AS total_indexes
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = 'bank_db';
