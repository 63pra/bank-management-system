-- =============================================================================
--  Bank Management System — Triggers
--  Run AFTER 01_schema.sql.
--
--  A trigger is the right tool only when the rule must hold no matter who is
--  writing — including a DBA at a mysql prompt. Anything else belongs in a
--  procedure or in Python, where it is visible and testable.
--
--  Five triggers, in two groups:
--
--  A. IMMUTABILITY (2)  — make `transactions` genuinely append-only.
--       This is load-bearing: the stored balance_after snapshot is only
--       trustworthy because no row can ever be edited after the fact. Without
--       these two triggers, "append-only" is a convention; with them it is a
--       guarantee the database enforces.
--
--  B. AUDIT (3)         — record who changed a balance, an account status, or a
--       customer's KYC state, with before/after JSON. Triggers are the only
--       place this can live: an audit trail written by the application can be
--       bypassed by not using the application.
--
--  DELIBERATELY NOT WRITTEN: a trigger that updates accounts.balance when a
--  transaction row is inserted. It is the most common "clever" trigger in
--  student bank projects and it is a mistake — it hides the money path, makes
--  the write order invisible, defeats FOR UPDATE locking (the trigger runs
--  after the lock decision has already been made), and turns a debuggable
--  procedure into action at a distance. sp_deposit / sp_withdraw /
--  sp_transfer_funds update the balance explicitly, in the open.
-- =============================================================================

USE bank_db;

DROP TRIGGER IF EXISTS trg_transactions_before_update;
DROP TRIGGER IF EXISTS trg_transactions_before_delete;
DROP TRIGGER IF EXISTS trg_accounts_after_update;
DROP TRIGGER IF EXISTS trg_customers_after_update;
DROP TRIGGER IF EXISTS trg_accounts_after_insert;

DELIMITER $$

-- =============================================================================
--  A1. The ledger cannot be edited.
-- =============================================================================
CREATE TRIGGER trg_transactions_before_update
BEFORE UPDATE ON transactions
FOR EACH ROW
BEGIN
    -- MESSAGE_TEXT is capped at 128 characters by the SQL standard; MySQL
    -- raises error 1648 "Data too long for condition item 'MESSAGE_TEXT'"
    -- rather than truncating, so the message has to be kept short. Found by
    -- scripts/verify_schema.py, which is exactly what that suite is for.
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'LEDGER_IMMUTABLE: transactions are append-only; insert a compensating entry instead of editing.',
            MYSQL_ERRNO  = 5100;
END$$


-- =============================================================================
--  A2. The ledger cannot be erased.
--
--  Together with ON DELETE RESTRICT on transactions.account_id, this means
--  financial history cannot be lost by any route: not by deleting the row, not
--  by deleting its account, and not by editing it.
-- =============================================================================
CREATE TRIGGER trg_transactions_before_delete
BEFORE DELETE ON transactions
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'LEDGER_IMMUTABLE: transactions cannot be deleted.',
            MYSQL_ERRNO  = 5101;
END$$


-- =============================================================================
--  B1. Audit every balance or status change on an account.
--
--  Fires only when something material changed — updated_at ticking over on its
--  own is not worth a row. `changed_by` prefers the session variable the
--  service layer sets (SET @app_user = 'EMP0007') and falls back to the MySQL
--  account, so a change made in Workbench is still attributed to somebody.
-- =============================================================================
CREATE TRIGGER trg_accounts_after_update
AFTER UPDATE ON accounts
FOR EACH ROW
BEGIN
    IF NEW.balance <> OLD.balance
       OR NEW.status <> OLD.status
       OR NOT (NEW.closed_date <=> OLD.closed_date) THEN

        INSERT INTO audit_logs (table_name, record_id, action,
                                old_values, new_values, changed_by)
        VALUES (
            'accounts',
            NEW.account_id,
            'UPDATE',
            JSON_OBJECT('balance',     OLD.balance,
                        'status',      OLD.status,
                        'closed_date', OLD.closed_date),
            JSON_OBJECT('balance',     NEW.balance,
                        'status',      NEW.status,
                        'closed_date', NEW.closed_date),
            COALESCE(@app_user, CURRENT_USER())
        );
    END IF;
END$$


-- =============================================================================
--  B2. Audit account creation.
--
--  An account appearing out of nowhere is exactly as interesting as a balance
--  change, and B1 cannot see inserts.
-- =============================================================================
CREATE TRIGGER trg_accounts_after_insert
AFTER INSERT ON accounts
FOR EACH ROW
BEGIN
    INSERT INTO audit_logs (table_name, record_id, action,
                            old_values, new_values, changed_by)
    VALUES (
        'accounts',
        NEW.account_id,
        'INSERT',
        NULL,
        JSON_OBJECT('account_number', NEW.account_number,
                    'customer_id',    NEW.customer_id,
                    'branch_id',      NEW.branch_id,
                    'account_type_id', NEW.account_type_id,
                    'balance',        NEW.balance,
                    'status',         NEW.status),
        COALESCE(@app_user, CURRENT_USER())
    );
END$$


-- =============================================================================
--  B3. Audit KYC and lifecycle changes on a customer.
--
--  Added in Phase 2 (the Phase 1 plan listed four triggers). Justification:
--  KYC status is the one customer attribute with a regulatory consequence, and
--  "who marked this customer VERIFIED, and when" is the first question an
--  auditor asks. Ordinary contact-detail edits are not logged — that would be
--  noise, and it is what updated_at is for.
-- =============================================================================
CREATE TRIGGER trg_customers_after_update
AFTER UPDATE ON customers
FOR EACH ROW
BEGIN
    IF NEW.kyc_status <> OLD.kyc_status
       OR NEW.status <> OLD.status THEN

        INSERT INTO audit_logs (table_name, record_id, action,
                                old_values, new_values, changed_by)
        VALUES (
            'customers',
            NEW.customer_id,
            'UPDATE',
            JSON_OBJECT('kyc_status', OLD.kyc_status, 'status', OLD.status),
            JSON_OBJECT('kyc_status', NEW.kyc_status, 'status', NEW.status),
            COALESCE(@app_user, CURRENT_USER())
        );
    END IF;
END$$

DELIMITER ;

SELECT 'Triggers created.' AS status, COUNT(*) AS trigger_count
FROM information_schema.TRIGGERS
WHERE TRIGGER_SCHEMA = 'bank_db';
