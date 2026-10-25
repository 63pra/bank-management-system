-- =============================================================================
--  Bank Management System — Stored Procedures
--  Run AFTER 01_schema.sql and 03_views.sql.
--
--  WHY PROCEDURES AT ALL?
--  Every money operation is a *sequence* of writes that must not be observable
--  half-done: read-and-lock the balance, update it, append a ledger row. If
--  that sequence lives in Python, then anything that talks to the database
--  another way — a second service, a batch job, a DBA in Workbench — can do
--  half of it. Putting it in the database makes the correct sequence the ONLY
--  sequence, and it keeps the lock window to a single network round trip
--  instead of three.
--
--  TRANSACTION OWNERSHIP
--  Each money procedure owns its own transaction (START TRANSACTION … COMMIT)
--  and declares:
--
--      DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
--
--  EXIT means: on ANY sql error — a failed CHECK, an FK violation, a deadlock,
--  a data-too-long — abandon the procedure, undo every write it has made, and
--  re-raise the original error to the caller unchanged. That is what makes a
--  partial transfer impossible. Callers therefore run with autocommit ON and
--  simply CALL; they must NOT open a transaction first, because START
--  TRANSACTION inside one implicitly commits the outer one.
--
--  ERROR CONTRACT
--  Business-rule failures SIGNAL SQLSTATE '45000' with a distinct MYSQL_ERRNO
--  in the 5000 range, so the Flask layer maps them to clean HTTP codes instead
--  of parsing message strings:
--     5001 ACCOUNT_NOT_FOUND        5005 SAME_ACCOUNT
--     5002 ACCOUNT_NOT_ACTIVE       5006 DAILY_LIMIT_EXCEEDED
--     5003 INVALID_AMOUNT           5007 ACCOUNT_NOT_EMPTY
--     5004 INSUFFICIENT_FUNDS       5008 CUSTOMER_NOT_FOUND
-- =============================================================================

USE bank_db;

DROP PROCEDURE IF EXISTS sp_next_reference;
DROP PROCEDURE IF EXISTS sp_deposit;
DROP PROCEDURE IF EXISTS sp_withdraw;
DROP PROCEDURE IF EXISTS sp_transfer_funds;
DROP PROCEDURE IF EXISTS sp_customer_account_summary;
DROP PROCEDURE IF EXISTS sp_close_account;

DELIMITER $$

-- =============================================================================
--  sp_next_reference — MySQL has no SEQUENCE object, so this emulates one.
--
--  UPDATE … SET current_value = LAST_INSERT_ID(current_value + 1) is the
--  documented MySQL idiom: the UPDATE takes an exclusive row lock held until
--  the caller's transaction ends, and the new value comes back through the
--  session's LAST_INSERT_ID() — which is per-connection, so two concurrent
--  callers cannot read each other's number.
--
--  Not called outside a money procedure: the row lock must be released by the
--  same COMMIT that writes the row using the reference.
-- =============================================================================
CREATE PROCEDURE sp_next_reference(
    IN  p_prefix VARCHAR(10),
    IN  p_pad    INT,
    OUT p_ref    VARCHAR(30)
)
    MODIFIES SQL DATA
BEGIN
    UPDATE ref_sequences
       SET current_value = LAST_INSERT_ID(current_value + 1)
     WHERE seq_name = p_prefix;

    SET p_ref = CONCAT(p_prefix,
                       DATE_FORMAT(NOW(), '%Y%m%d'),
                       LPAD(LAST_INSERT_ID(), p_pad, '0'));
END$$


-- =============================================================================
--  sp_deposit
--
--  Validation performed:
--    * amount must be strictly positive and within a sane single-txn ceiling
--    * account must exist
--    * account must be ACTIVE (a FROZEN, DORMANT or CLOSED account rejects
--      credits too — a frozen account is frozen in both directions)
--  Then: lock the row, update the balance, append exactly one ledger row.
-- =============================================================================
CREATE PROCEDURE sp_deposit(
    IN  p_account_id  INT UNSIGNED,
    IN  p_amount      DECIMAL(15,2),
    IN  p_channel     VARCHAR(10),
    IN  p_description VARCHAR(255),
    IN  p_employee_id INT UNSIGNED,
    OUT p_reference   VARCHAR(30),
    OUT p_new_balance DECIMAL(15,2)
)
    MODIFIES SQL DATA
BEGIN
    DECLARE v_balance DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_status  VARCHAR(10)   DEFAULT NULL;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    IF p_amount IS NULL OR p_amount <= 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INVALID_AMOUNT: deposit amount must be greater than zero',
                MYSQL_ERRNO  = 5003;
    END IF;

    IF p_amount > 10000000.00 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INVALID_AMOUNT: single deposit exceeds the 1,00,00,000 ceiling',
                MYSQL_ERRNO  = 5003;
    END IF;

    START TRANSACTION;

    -- FOR UPDATE: take an exclusive lock so a concurrent deposit/withdrawal on
    -- the same account queues behind us instead of reading a stale balance.
    SELECT balance, status
      INTO v_balance, v_status
      FROM accounts
     WHERE account_id = p_account_id
     FOR UPDATE;

    IF v_status IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_FOUND', MYSQL_ERRNO = 5001;
    END IF;

    IF v_status <> 'ACTIVE' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_ACTIVE: account is not open for transactions',
                MYSQL_ERRNO  = 5002;
    END IF;

    SET p_new_balance = v_balance + p_amount;

    UPDATE accounts
       SET balance = p_new_balance
     WHERE account_id = p_account_id;

    CALL sp_next_reference('TXN', 9, p_reference);

    INSERT INTO transactions
        (reference_no, account_id, txn_type, amount, balance_after,
         channel, status, description, performed_by_employee_id)
    VALUES
        (p_reference, p_account_id, 'DEPOSIT', p_amount, p_new_balance,
         COALESCE(p_channel, 'BRANCH'), 'SUCCESS', p_description, p_employee_id);

    COMMIT;
END$$


-- =============================================================================
--  sp_withdraw
--
--  Everything sp_deposit validates, plus the two rules that make a withdrawal
--  different:
--    * the resulting balance must not fall below the ACCOUNT TYPE's minimum
--      balance (savings 1000, current 5000, salary 0) — a stricter rule than
--      the table's CHECK (balance >= 0), which remains as the backstop
--    * the day's withdrawals so far plus this one must not exceed the account
--      type's daily_withdrawal_limit
--
--  The daily-limit check reads the ledger for today only, which is an index
--  range scan on (account_id, txn_type, txn_date) — one of the composite
--  indexes in 02_indexes.sql exists precisely for this path.
-- =============================================================================
CREATE PROCEDURE sp_withdraw(
    IN  p_account_id  INT UNSIGNED,
    IN  p_amount      DECIMAL(15,2),
    IN  p_channel     VARCHAR(10),
    IN  p_description VARCHAR(255),
    IN  p_employee_id INT UNSIGNED,
    OUT p_reference   VARCHAR(30),
    OUT p_new_balance DECIMAL(15,2)
)
    MODIFIES SQL DATA
BEGIN
    DECLARE v_balance     DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_status      VARCHAR(10)   DEFAULT NULL;
    DECLARE v_min_balance DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_daily_limit DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_today_total DECIMAL(15,2) DEFAULT 0.00;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    IF p_amount IS NULL OR p_amount <= 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INVALID_AMOUNT: withdrawal amount must be greater than zero',
                MYSQL_ERRNO  = 5003;
    END IF;

    START TRANSACTION;

    SELECT a.balance, a.status, at.min_balance, at.daily_withdrawal_limit
      INTO v_balance, v_status, v_min_balance, v_daily_limit
      FROM accounts a
      JOIN account_types at ON at.account_type_id = a.account_type_id
     WHERE a.account_id = p_account_id
     FOR UPDATE;

    IF v_status IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_FOUND', MYSQL_ERRNO = 5001;
    END IF;

    IF v_status <> 'ACTIVE' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_ACTIVE: account is not open for transactions',
                MYSQL_ERRNO  = 5002;
    END IF;

    -- Two different failures share errno 5004 but must not share a message.
    -- "You do not have the money" and "you have it but the product requires a
    -- floor balance" lead the customer to different actions, and a single
    -- message for both is the kind of vagueness that generates support calls.
    IF p_amount > v_balance THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INSUFFICIENT_FUNDS: the account balance is lower than the requested amount',
                MYSQL_ERRNO  = 5004;
    END IF;

    IF (v_balance - p_amount) < v_min_balance THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INSUFFICIENT_FUNDS: this would take the account below its minimum balance',
                MYSQL_ERRNO  = 5004;
    END IF;

    SELECT COALESCE(SUM(amount), 0.00)
      INTO v_today_total
      FROM transactions
     WHERE account_id = p_account_id
       AND txn_type   IN ('WITHDRAWAL', 'TRANSFER_OUT')
       AND status     = 'SUCCESS'
       -- sargable: a half-open range on the indexed column, NOT DATE(txn_date)
       AND txn_date  >= CURDATE()
       AND txn_date   < CURDATE() + INTERVAL 1 DAY;

    IF (v_today_total + p_amount) > v_daily_limit THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'DAILY_LIMIT_EXCEEDED: this would exceed the daily withdrawal limit',
                MYSQL_ERRNO  = 5006;
    END IF;

    SET p_new_balance = v_balance - p_amount;

    UPDATE accounts
       SET balance = p_new_balance
     WHERE account_id = p_account_id;

    CALL sp_next_reference('TXN', 9, p_reference);

    INSERT INTO transactions
        (reference_no, account_id, txn_type, amount, balance_after,
         channel, status, description, performed_by_employee_id)
    VALUES
        (p_reference, p_account_id, 'WITHDRAWAL', p_amount, p_new_balance,
         COALESCE(p_channel, 'BRANCH'), 'SUCCESS', p_description, p_employee_id);

    COMMIT;
END$$


-- =============================================================================
--  sp_transfer_funds  — the ACID centrepiece
--
--  Writes five rows: 1 transfers parent, 2 accounts updates, 2 transactions
--  legs. All inside one transaction, so the four ways this could go wrong are
--  all covered:
--
--    money leaves A but never arrives at B   -> impossible: same transaction
--    ledger says it happened, balance says no -> impossible: same transaction
--    two concurrent transfers overdraw A      -> impossible: SELECT … FOR UPDATE
--                                                serialises them on A's row
--    A→B and B→A deadlock each other          -> impossible: both lock the
--                                                LOWER account_id first, so
--                                                they queue instead of forming
--                                                a cycle
--
--  The lock-ordering rule is the part most people miss. Without it, transfer 1
--  holds A and waits for B while transfer 2 holds B and waits for A; InnoDB
--  detects the cycle and kills one with error 1213. Acquiring in a global,
--  agreed order (ascending account_id) makes a cycle impossible to form.
-- =============================================================================
CREATE PROCEDURE sp_transfer_funds(
    IN  p_from_account_id INT UNSIGNED,
    IN  p_to_account_id   INT UNSIGNED,
    IN  p_amount          DECIMAL(15,2),
    IN  p_description     VARCHAR(255),
    IN  p_employee_id     INT UNSIGNED,
    OUT p_transfer_ref    VARCHAR(30),
    OUT p_from_balance    DECIMAL(15,2),
    OUT p_to_balance      DECIMAL(15,2)
)
    MODIFIES SQL DATA
BEGIN
    DECLARE v_from_balance DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_from_status  VARCHAR(10)   DEFAULT NULL;
    DECLARE v_from_min     DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_to_balance   DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_to_status    VARCHAR(10)   DEFAULT NULL;
    DECLARE v_transfer_id  BIGINT UNSIGNED;
    DECLARE v_ref_out      VARCHAR(30);
    DECLARE v_ref_in       VARCHAR(30);

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    IF p_amount IS NULL OR p_amount <= 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INVALID_AMOUNT: transfer amount must be greater than zero',
                MYSQL_ERRNO  = 5003;
    END IF;

    IF p_from_account_id = p_to_account_id THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'SAME_ACCOUNT: source and destination must differ',
                MYSQL_ERRNO  = 5005;
    END IF;

    START TRANSACTION;

    -- ---- deadlock-free lock acquisition: always the lower id first ----------
    IF p_from_account_id < p_to_account_id THEN
        SELECT a.balance, a.status, at.min_balance
          INTO v_from_balance, v_from_status, v_from_min
          FROM accounts a JOIN account_types at ON at.account_type_id = a.account_type_id
         WHERE a.account_id = p_from_account_id FOR UPDATE;

        SELECT a.balance, a.status
          INTO v_to_balance, v_to_status
          FROM accounts a
         WHERE a.account_id = p_to_account_id FOR UPDATE;
    ELSE
        SELECT a.balance, a.status
          INTO v_to_balance, v_to_status
          FROM accounts a
         WHERE a.account_id = p_to_account_id FOR UPDATE;

        SELECT a.balance, a.status, at.min_balance
          INTO v_from_balance, v_from_status, v_from_min
          FROM accounts a JOIN account_types at ON at.account_type_id = a.account_type_id
         WHERE a.account_id = p_from_account_id FOR UPDATE;
    END IF;

    IF v_from_status IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_FOUND: source account does not exist',
                MYSQL_ERRNO  = 5001;
    END IF;

    IF v_to_status IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_FOUND: destination account does not exist',
                MYSQL_ERRNO  = 5001;
    END IF;

    IF v_from_status <> 'ACTIVE' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_ACTIVE: source account is not open',
                MYSQL_ERRNO  = 5002;
    END IF;

    IF v_to_status <> 'ACTIVE' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_ACTIVE: destination account is not open',
                MYSQL_ERRNO  = 5002;
    END IF;

    IF p_amount > v_from_balance THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INSUFFICIENT_FUNDS: the source balance is lower than the transfer amount',
                MYSQL_ERRNO  = 5004;
    END IF;

    IF (v_from_balance - p_amount) < v_from_min THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INSUFFICIENT_FUNDS: this would take the source account below its minimum balance',
                MYSQL_ERRNO  = 5004;
    END IF;

    SET p_from_balance = v_from_balance - p_amount;
    SET p_to_balance   = v_to_balance   + p_amount;

    -- ---- 1. parent record ---------------------------------------------------
    CALL sp_next_reference('TRF', 7, p_transfer_ref);

    INSERT INTO transfers
        (transfer_ref, from_account_id, to_account_id, amount, status,
         description, initiated_by_employee_id)
    VALUES
        (p_transfer_ref, p_from_account_id, p_to_account_id, p_amount, 'PENDING',
         p_description, p_employee_id);

    SET v_transfer_id = LAST_INSERT_ID();

    -- ---- 2. move the money --------------------------------------------------
    UPDATE accounts SET balance = p_from_balance WHERE account_id = p_from_account_id;
    UPDATE accounts SET balance = p_to_balance   WHERE account_id = p_to_account_id;

    -- ---- 3. both ledger legs ------------------------------------------------
    CALL sp_next_reference('TXN', 9, v_ref_out);
    INSERT INTO transactions
        (reference_no, account_id, txn_type, amount, balance_after,
         counterparty_account_id, transfer_id, channel, status, description,
         performed_by_employee_id)
    VALUES
        (v_ref_out, p_from_account_id, 'TRANSFER_OUT', p_amount, p_from_balance,
         p_to_account_id, v_transfer_id, 'ONLINE', 'SUCCESS', p_description,
         p_employee_id);

    CALL sp_next_reference('TXN', 9, v_ref_in);
    INSERT INTO transactions
        (reference_no, account_id, txn_type, amount, balance_after,
         counterparty_account_id, transfer_id, channel, status, description,
         performed_by_employee_id)
    VALUES
        (v_ref_in, p_to_account_id, 'TRANSFER_IN', p_amount, p_to_balance,
         p_from_account_id, v_transfer_id, 'ONLINE', 'SUCCESS', p_description,
         p_employee_id);

    -- ---- 4. only now is the transfer complete -------------------------------
    UPDATE transfers
       SET status = 'COMPLETED', completed_at = NOW()
     WHERE transfer_id = v_transfer_id;

    COMMIT;
END$$


-- =============================================================================
--  sp_customer_account_summary
--
--  Returns two result sets: the customer's accounts, and a one-row roll-up.
--  Useful because the customer-detail page needs exactly this and nothing else,
--  and because it gives an interviewer something to CALL that is obviously not
--  a CRUD wrapper.
-- =============================================================================
CREATE PROCEDURE sp_customer_account_summary(
    IN p_customer_id INT UNSIGNED
)
    READS SQL DATA
BEGIN
    DECLARE v_exists INT DEFAULT 0;

    SELECT COUNT(*) INTO v_exists FROM customers WHERE customer_id = p_customer_id;

    IF v_exists = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'CUSTOMER_NOT_FOUND', MYSQL_ERRNO = 5008;
    END IF;

    -- result set 1: one row per account
    SELECT
        account_id, account_number, account_type, account_type_name,
        current_balance, account_status, opened_date, branch_name
    FROM vw_customer_account_summary
    WHERE customer_id = p_customer_id
    ORDER BY opened_date;

    -- result set 2: the roll-up
    SELECT
        c.customer_id,
        c.customer_code,
        CONCAT_WS(' ', c.first_name, c.last_name)          AS customer_name,
        c.kyc_status,
        c.status,
        COUNT(a.account_id)                                AS total_accounts,
        COALESCE(SUM(a.status = 'ACTIVE'), 0)              AS active_accounts,
        COALESCE(SUM(a.balance), 0.00)                     AS total_balance,
        MIN(a.opened_date)                                 AS first_account_opened
    FROM customers c
    LEFT JOIN accounts a ON a.customer_id = c.customer_id
    WHERE c.customer_id = p_customer_id
    GROUP BY c.customer_id, c.customer_code, c.first_name, c.last_name,
             c.kyc_status, c.status;
END$$


-- =============================================================================
--  sp_close_account
--
--  A closure is a state change with preconditions, not a DELETE. The ledger
--  rows stay; only the account's status changes. Refusing to close a non-empty
--  account is the rule that keeps vw_account_balance_check meaningful.
-- =============================================================================
CREATE PROCEDURE sp_close_account(
    IN p_account_id  INT UNSIGNED,
    IN p_employee_id INT UNSIGNED
)
    MODIFIES SQL DATA
BEGIN
    DECLARE v_balance DECIMAL(15,2) DEFAULT NULL;
    DECLARE v_status  VARCHAR(10)   DEFAULT NULL;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;

    SELECT balance, status INTO v_balance, v_status
      FROM accounts WHERE account_id = p_account_id FOR UPDATE;

    IF v_status IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_FOUND', MYSQL_ERRNO = 5001;
    END IF;

    IF v_status = 'CLOSED' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_ACTIVE: account is already closed',
                MYSQL_ERRNO  = 5002;
    END IF;

    IF v_balance <> 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'ACCOUNT_NOT_EMPTY: withdraw or transfer the remaining balance first',
                MYSQL_ERRNO  = 5007;
    END IF;

    UPDATE accounts
       SET status = 'CLOSED', closed_date = CURDATE()
     WHERE account_id = p_account_id;

    COMMIT;
END$$

DELIMITER ;

SELECT 'Procedures created.' AS status, COUNT(*) AS procedure_count
FROM information_schema.ROUTINES
WHERE ROUTINE_SCHEMA = 'bank_db' AND ROUTINE_TYPE = 'PROCEDURE';
