USE bank_db;

DROP TRIGGER IF EXISTS trg_transactions_before_update;
DROP TRIGGER IF EXISTS trg_transactions_before_delete;
DROP TRIGGER IF EXISTS trg_accounts_after_update;
DROP TRIGGER IF EXISTS trg_customers_after_update;
DROP TRIGGER IF EXISTS trg_accounts_after_insert;

DELIMITER $$

CREATE TRIGGER trg_transactions_before_update
BEFORE UPDATE ON transactions
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'LEDGER_IMMUTABLE: transactions are append-only; insert a compensating entry instead of editing.',
            MYSQL_ERRNO  = 5100;
END$$

CREATE TRIGGER trg_transactions_before_delete
BEFORE DELETE ON transactions
FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'LEDGER_IMMUTABLE: transactions cannot be deleted.',
            MYSQL_ERRNO  = 5101;
END$$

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
