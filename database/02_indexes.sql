USE bank_db;

CREATE INDEX idx_txn_account_date ON transactions (account_id, txn_date DESC);

CREATE INDEX idx_txn_date ON transactions (txn_date);

CREATE INDEX idx_txn_type_date ON transactions (txn_type, txn_date);

CREATE INDEX idx_txn_acct_type_date ON transactions (account_id, txn_type, txn_date);

CREATE INDEX idx_acct_customer_status ON accounts (customer_id, status);
CREATE INDEX idx_acct_branch_status ON accounts (branch_id, status);

CREATE INDEX idx_acct_type_status ON accounts (account_type_id, status);

CREATE INDEX idx_cust_status_kyc ON customers (status, kyc_status);

CREATE INDEX idx_cust_created ON customers (created_at);

CREATE INDEX idx_cust_name ON customers (last_name, first_name);

CREATE INDEX idx_transfer_from_date ON transfers (from_account_id, initiated_at);

CREATE INDEX idx_transfer_to_date ON transfers (to_account_id, initiated_at);

CREATE INDEX idx_transfer_status_date ON transfers (status, initiated_at);

CREATE INDEX idx_audit_table_record ON audit_logs (table_name, record_id, changed_at);

SELECT 'Indexes applied.' AS status,
       COUNT(DISTINCT TABLE_NAME, INDEX_NAME) AS total_indexes
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = 'bank_db';
