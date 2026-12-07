DROP DATABASE IF EXISTS bank_db;
CREATE DATABASE bank_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;
USE bank_db;

SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE branches (
    branch_id       INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    branch_code     VARCHAR(10)     NOT NULL,
    branch_name     VARCHAR(100)    NOT NULL,
    ifsc_code       CHAR(11)        NOT NULL,
    address_line1   VARCHAR(150)    NOT NULL,
    city            VARCHAR(60)     NOT NULL,
    state           VARCHAR(60)     NOT NULL,
    pincode         CHAR(6)         NOT NULL,
    phone           VARCHAR(15)     NOT NULL,
    opened_date     DATE            NOT NULL,
    is_active       BOOLEAN         NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP
                                             ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (branch_id),
    UNIQUE KEY uq_branches_code (branch_code),
    UNIQUE KEY uq_branches_ifsc (ifsc_code),

    CONSTRAINT chk_branches_ifsc    CHECK (ifsc_code REGEXP '^[A-Z]{4}0[A-Z0-9]{6}$'),
    CONSTRAINT chk_branches_pincode CHECK (pincode   REGEXP '^[1-9][0-9]{5}$'),
    CONSTRAINT chk_branches_phone   CHECK (phone     REGEXP '^[0-9]{10,15}$')
) ENGINE = InnoDB;

CREATE TABLE account_types (
    account_type_id         TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
    type_code               VARCHAR(20)      NOT NULL,
    type_name               VARCHAR(50)      NOT NULL,
    min_balance             DECIMAL(15,2)    NOT NULL DEFAULT 0.00,
    interest_rate           DECIMAL(5,4)     NOT NULL DEFAULT 0.0000,
    daily_withdrawal_limit  DECIMAL(15,2)    NOT NULL,
    description             VARCHAR(255)     NULL,
    is_active               BOOLEAN          NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at              TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP
                                                      ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (account_type_id),
    UNIQUE KEY uq_acct_types_code (type_code),

    CONSTRAINT chk_acct_types_minbal   CHECK (min_balance >= 0),
    CONSTRAINT chk_acct_types_interest CHECK (interest_rate >= 0 AND interest_rate <= 0.5000),
    CONSTRAINT chk_acct_types_limit    CHECK (daily_withdrawal_limit > 0)
) ENGINE = InnoDB;

CREATE TABLE customers (
    customer_id     INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    customer_code   CHAR(10)        NOT NULL,
    first_name      VARCHAR(60)     NOT NULL,
    last_name       VARCHAR(60)     NOT NULL,
    date_of_birth   DATE            NOT NULL,
    gender          ENUM('MALE','FEMALE','OTHER') NULL,
    email           VARCHAR(120)    NOT NULL,
    phone           VARCHAR(15)     NOT NULL,
    address_line1   VARCHAR(150)    NOT NULL,
    address_line2   VARCHAR(150)    NULL,
    city            VARCHAR(60)     NOT NULL,
    state           VARCHAR(60)     NOT NULL,
    pincode         CHAR(6)         NOT NULL,
    kyc_status      ENUM('PENDING','VERIFIED','REJECTED') NOT NULL DEFAULT 'PENDING',
    kyc_verified_at DATETIME        NULL,
    status          ENUM('ACTIVE','INACTIVE','CLOSED')    NOT NULL DEFAULT 'ACTIVE',
    created_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP
                                             ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (customer_id),
    UNIQUE KEY uq_customers_code  (customer_code),
    UNIQUE KEY uq_customers_email (email),
    UNIQUE KEY uq_customers_phone (phone),

    CONSTRAINT chk_customers_dob     CHECK (date_of_birth <= DATE '2008-01-01'),
    CONSTRAINT chk_customers_email   CHECK (email LIKE '%_@_%._%'),
    CONSTRAINT chk_customers_phone   CHECK (phone   REGEXP '^[0-9]{10}$'),
    CONSTRAINT chk_customers_pincode CHECK (pincode REGEXP '^[1-9][0-9]{5}$'),
    CONSTRAINT chk_customers_kyc_ts  CHECK (kyc_status <> 'VERIFIED' OR kyc_verified_at IS NOT NULL)
) ENGINE = InnoDB;

CREATE TABLE employees (
    employee_id     INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    employee_code   VARCHAR(10)     NOT NULL,
    branch_id       INT UNSIGNED    NOT NULL,
    full_name       VARCHAR(120)    NOT NULL,
    email           VARCHAR(120)    NOT NULL,
    password_hash   CHAR(60)        NOT NULL,          -- bcrypt, always 60 chars
    role            ENUM('TELLER','MANAGER','ADMIN') NOT NULL DEFAULT 'TELLER',
    is_active       BOOLEAN         NOT NULL DEFAULT TRUE,
    last_login_at   DATETIME        NULL,
    created_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP
                                             ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (employee_id),
    UNIQUE KEY uq_employees_code  (employee_code),
    UNIQUE KEY uq_employees_email (email),

    CONSTRAINT fk_employees_branch
        FOREIGN KEY (branch_id) REFERENCES branches (branch_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,

    CONSTRAINT chk_employees_email CHECK (email LIKE '%_@_%._%')
) ENGINE = InnoDB;

CREATE TABLE accounts (
    account_id      INT UNSIGNED    NOT NULL AUTO_INCREMENT,
    account_number  CHAR(12)        NOT NULL,
    customer_id     INT UNSIGNED    NOT NULL,
    branch_id       INT UNSIGNED    NOT NULL,
    account_type_id TINYINT UNSIGNED NOT NULL,
    balance         DECIMAL(15,2)   NOT NULL DEFAULT 0.00,
    status          ENUM('ACTIVE','FROZEN','DORMANT','CLOSED') NOT NULL DEFAULT 'ACTIVE',
    opened_date     DATE            NOT NULL,
    closed_date     DATE            NULL,
    created_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP
                                             ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (account_id),
    UNIQUE KEY uq_accounts_number (account_number),

    CONSTRAINT fk_accounts_customer
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_accounts_branch
        FOREIGN KEY (branch_id) REFERENCES branches (branch_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_accounts_type
        FOREIGN KEY (account_type_id) REFERENCES account_types (account_type_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,

    CONSTRAINT chk_accounts_number  CHECK (account_number REGEXP '^[0-9]{12}$'),
    CONSTRAINT chk_accounts_balance CHECK (balance >= 0),
    CONSTRAINT chk_accounts_closed  CHECK (closed_date IS NULL OR closed_date >= opened_date),
    CONSTRAINT chk_accounts_closed_status
        CHECK ((status = 'CLOSED' AND closed_date IS NOT NULL)
            OR (status <> 'CLOSED' AND closed_date IS NULL))
) ENGINE = InnoDB;

CREATE TABLE transfers (
    transfer_id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    transfer_ref             CHAR(18)        NOT NULL,
    from_account_id          INT UNSIGNED    NOT NULL,
    to_account_id            INT UNSIGNED    NOT NULL,
    amount                   DECIMAL(15,2)   NOT NULL,
    status                   ENUM('PENDING','COMPLETED','FAILED','REVERSED')
                                             NOT NULL DEFAULT 'PENDING',
    description              VARCHAR(255)    NULL,
    initiated_by_employee_id INT UNSIGNED    NULL,
    initiated_at             DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at             DATETIME        NULL,

    PRIMARY KEY (transfer_id),
    UNIQUE KEY uq_transfers_ref (transfer_ref),

    CONSTRAINT fk_transfers_from
        FOREIGN KEY (from_account_id) REFERENCES accounts (account_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_transfers_to
        FOREIGN KEY (to_account_id) REFERENCES accounts (account_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_transfers_employee
        FOREIGN KEY (initiated_by_employee_id) REFERENCES employees (employee_id)
        ON DELETE SET NULL ON UPDATE RESTRICT,

    CONSTRAINT chk_transfers_amount   CHECK (amount > 0),
    CONSTRAINT chk_transfers_distinct CHECK (from_account_id <> to_account_id),
    CONSTRAINT chk_transfers_completed
        CHECK (status <> 'COMPLETED' OR completed_at IS NOT NULL)
) ENGINE = InnoDB;

CREATE TABLE transactions (
    transaction_id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    reference_no             CHAR(20)        NOT NULL,
    account_id               INT UNSIGNED    NOT NULL,
    txn_type                 ENUM('DEPOSIT','WITHDRAWAL','TRANSFER_IN','TRANSFER_OUT') NOT NULL,
    amount                   DECIMAL(15,2)   NOT NULL,   -- always positive; direction is txn_type
    balance_after            DECIMAL(15,2)   NOT NULL,
    counterparty_account_id  INT UNSIGNED    NULL,
    transfer_id              BIGINT UNSIGNED NULL,
    channel                  ENUM('BRANCH','ATM','ONLINE','UPI') NOT NULL DEFAULT 'BRANCH',
    status                   ENUM('SUCCESS','FAILED','REVERSED') NOT NULL DEFAULT 'SUCCESS',
    description              VARCHAR(255)    NULL,
    performed_by_employee_id INT UNSIGNED    NULL,
    txn_date                 DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (transaction_id),
    UNIQUE KEY uq_transactions_ref (reference_no),

    CONSTRAINT fk_txn_account
        FOREIGN KEY (account_id) REFERENCES accounts (account_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,          -- the ledger is sacred
    CONSTRAINT fk_txn_counterparty
        FOREIGN KEY (counterparty_account_id) REFERENCES accounts (account_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_txn_transfer
        FOREIGN KEY (transfer_id) REFERENCES transfers (transfer_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_txn_employee
        FOREIGN KEY (performed_by_employee_id) REFERENCES employees (employee_id)
        ON DELETE SET NULL ON UPDATE RESTRICT,          -- staff leave, ledger stays

    CONSTRAINT chk_txn_amount   CHECK (amount > 0),
    CONSTRAINT chk_txn_balance  CHECK (balance_after >= 0),
    CONSTRAINT chk_txn_transfer_link
        CHECK (txn_type IN ('TRANSFER_IN','TRANSFER_OUT') OR transfer_id IS NULL),
    CONSTRAINT chk_txn_counterparty
        CHECK (counterparty_account_id IS NULL OR counterparty_account_id <> account_id)
) ENGINE = InnoDB;

CREATE TABLE beneficiaries (
    beneficiary_id             INT UNSIGNED NOT NULL AUTO_INCREMENT,
    customer_id                INT UNSIGNED NOT NULL,
    beneficiary_name           VARCHAR(120) NOT NULL,
    beneficiary_account_number VARCHAR(20)  NOT NULL,
    beneficiary_ifsc           CHAR(11)     NOT NULL,
    nickname                   VARCHAR(50)  NULL,
    linked_account_id          INT UNSIGNED NULL,      -- set when the payee banks here
    is_active                  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at                 TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at                 TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
                                                     ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (beneficiary_id),
    UNIQUE KEY uq_beneficiary_per_customer (customer_id, beneficiary_account_number),

    CONSTRAINT fk_beneficiaries_customer
        FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON DELETE CASCADE ON UPDATE RESTRICT,
    CONSTRAINT fk_beneficiaries_account
        FOREIGN KEY (linked_account_id) REFERENCES accounts (account_id)
        ON DELETE SET NULL ON UPDATE RESTRICT,

    CONSTRAINT chk_beneficiaries_ifsc CHECK (beneficiary_ifsc REGEXP '^[A-Z]{4}0[A-Z0-9]{6}$')
) ENGINE = InnoDB;

CREATE TABLE audit_logs (
    audit_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    table_name  VARCHAR(64)     NOT NULL,
    record_id   BIGINT UNSIGNED NOT NULL,
    action      ENUM('INSERT','UPDATE','DELETE') NOT NULL,
    old_values  JSON            NULL,
    new_values  JSON            NULL,
    changed_by  VARCHAR(100)    NOT NULL,
    changed_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (audit_id)
) ENGINE = InnoDB;

CREATE TABLE ref_sequences (
    seq_name      VARCHAR(30)     NOT NULL,
    current_value BIGINT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (seq_name)
) ENGINE = InnoDB;

INSERT INTO ref_sequences (seq_name, current_value) VALUES
    ('TXN', 0),
    ('TRF', 0);

INSERT INTO account_types
    (type_code, type_name, min_balance, interest_rate, daily_withdrawal_limit, description)
VALUES
    ('SAVINGS', 'Savings Account',  1000.00, 0.0350,  50000.00,
     'Interest-bearing personal account with a minimum balance requirement.'),
    ('CURRENT', 'Current Account',  5000.00, 0.0000, 200000.00,
     'Business account with a high withdrawal limit and no interest.'),
    ('SALARY',  'Salary Account',      0.00, 0.0300, 100000.00,
     'Zero-balance account credited by an employer.');

SELECT 'Schema created.' AS status,
       COUNT(*)          AS tables_created
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'bank_db';
