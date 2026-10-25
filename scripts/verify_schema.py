#!/usr/bin/env python3
"""
Phase 2 self-check: prove the database enforces what the design claims.

Every case below is run as raw SQL against the live database -- no Flask, no
Python validation in the way. If a constraint only exists in the application
layer, these tests fail. That is the point.

    python scripts/verify_schema.py

Exits non-zero if any check fails.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

DB = os.getenv("DB_NAME", "bank_db")
MYSQL = ["mysql", f"--host={os.getenv('DB_HOST', '127.0.0.1')}",
         f"--port={os.getenv('DB_PORT', '3306')}",
         f"--user={os.getenv('DB_USER', 'root')}",
         "--default-character-set=utf8mb4", "-N", "-B", DB]
ENV = os.environ.copy()
if os.getenv("DB_PASSWORD"):
    ENV["MYSQL_PWD"] = os.getenv("DB_PASSWORD")


# Resolved into session variables before every statement.
#
# Why not inline the sub-selects? Because MySQL rejects
#   DELETE FROM customers WHERE customer_id = (SELECT ... FROM customers ...)
# with error 1093, "You can't specify target table for update in FROM clause" --
# a table cannot be read by a subquery of the statement that is modifying it.
# Resolving the ids first sidesteps it. (MySQL-specific; PostgreSQL allows it.)
VARS = """
SET @a1   = (SELECT account_id     FROM accounts      WHERE account_number = '999900000001');
SET @a2   = (SELECT account_id     FROM accounts      WHERE account_number = '999900000002');
SET @cust = (SELECT customer_id    FROM customers     WHERE customer_code  = 'VER0000001');
SET @br   = (SELECT branch_id      FROM branches      WHERE branch_code    = 'VER001');
SET @st   = (SELECT account_type_id FROM account_types WHERE type_code     = 'SAVINGS');
SET @emp  = (SELECT employee_id    FROM employees     WHERE employee_code  = 'VEREMP1');
"""


def run(sql: str, with_vars: bool = True) -> tuple[int, str, str]:
    payload = (VARS + sql) if with_vars else sql
    p = subprocess.run(MYSQL, input=payload, text=True, env=ENV,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


PASS, FAIL = [], []


def expect_error(label: str, sql: str, errno: int | None = None,
                 contains: str | None = None) -> None:
    """The statement MUST be rejected by the database."""
    rc, _out, err = run(sql)
    if rc == 0:
        FAIL.append(f"{label}: statement was ACCEPTED but should have failed")
        return
    if errno is not None and f"ERROR {errno}" not in err:
        FAIL.append(f"{label}: expected error {errno}, got -> {err.splitlines()[0]}")
        return
    if contains is not None and contains not in err:
        FAIL.append(f"{label}: expected message containing {contains!r}, got -> {err.splitlines()[0]}")
        return
    PASS.append(f"{label}  [rejected: {err.splitlines()[0][:90]}]")


def expect_ok(label: str, sql: str, want: str | None = None) -> None:
    """The statement MUST succeed, and optionally return `want`."""
    rc, out, err = run(sql)
    if rc != 0:
        FAIL.append(f"{label}: failed -> {err.splitlines()[0] if err else '?'}")
        return
    if want is not None and out.strip() != want:
        FAIL.append(f"{label}: expected {want!r}, got {out.strip()!r}")
        return
    PASS.append(f"{label}  [{out.strip()[:60] or 'ok'}]")


# -- fixture -----------------------------------------------------------------
FIXTURE = """
DELETE FROM beneficiaries WHERE customer_id IN (SELECT customer_id FROM customers WHERE customer_code LIKE 'VER%');
UPDATE accounts SET status='ACTIVE', closed_date=NULL WHERE account_number LIKE '9999%';
INSERT INTO branches (branch_code, branch_name, ifsc_code, address_line1, city, state,
                      pincode, phone, opened_date)
SELECT 'VER001','Verify Branch','VRFY0000001','1 Test Road','Bengaluru','Karnataka',
       '560001','9800000000','2020-01-01'
WHERE NOT EXISTS (SELECT 1 FROM branches WHERE branch_code='VER001');

INSERT INTO customers (customer_code, first_name, last_name, date_of_birth, email, phone,
                       address_line1, city, state, pincode, kyc_status, kyc_verified_at)
SELECT 'VER0000001','Test','Customer','1990-05-05','verify.customer@example.com','9800000001',
       '1 Test Road','Bengaluru','Karnataka','560001','VERIFIED', NOW()
WHERE NOT EXISTS (SELECT 1 FROM customers WHERE customer_code='VER0000001');

INSERT INTO employees (employee_code, branch_id, full_name, email, password_hash, role)
SELECT 'VEREMP1', (SELECT branch_id FROM branches WHERE branch_code='VER001'),
       'Verify Teller','verify.teller@example.com',
       '$2b$12$abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyza','TELLER'
WHERE NOT EXISTS (SELECT 1 FROM employees WHERE employee_code='VEREMP1');

INSERT INTO accounts (account_number, customer_id, branch_id, account_type_id, balance, opened_date)
SELECT '999900000001',
       (SELECT customer_id FROM customers WHERE customer_code='VER0000001'),
       (SELECT branch_id   FROM branches  WHERE branch_code='VER001'),
       (SELECT account_type_id FROM account_types WHERE type_code='SAVINGS'),
       0.00, '2022-01-01'
WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE account_number='999900000001');

INSERT INTO accounts (account_number, customer_id, branch_id, account_type_id, balance, opened_date)
SELECT '999900000002',
       (SELECT customer_id FROM customers WHERE customer_code='VER0000001'),
       (SELECT branch_id   FROM branches  WHERE branch_code='VER001'),
       (SELECT account_type_id FROM account_types WHERE type_code='SAVINGS'),
       0.00, '2022-01-01'
WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE account_number='999900000002');
"""

A1, A2, CUST, BR, ST, EMP = "@a1", "@a2", "@cust", "@br", "@st", "@emp"


def rebuild() -> None:
    """Rebuild the schema from database/01..05 before verifying.

    The alternative -- making the fixture idempotent -- is not possible here,
    and the reason is itself a design point: the ledger triggers forbid DELETE
    on `transactions`, so a second run cannot reset the balances it created and
    every balance assertion would drift. A schema verifier should start from a
    known-empty schema anyway.

    DESTRUCTIVE: drops and recreates the database named in DB_NAME.
    """
    print(f"Rebuilding {DB} from database/01..05 ...")
    for name in ("01_schema.sql", "02_indexes.sql", "03_views.sql",
                 "04_procedures.sql", "05_triggers.sql"):
        sql = (ROOT / "database" / name).read_text(encoding="utf-8")
        if DB != "bank_db":
            sql = sql.replace("bank_db", DB)
        p = subprocess.run(MYSQL[:-1], input=sql, text=True, env=ENV,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            print(f"  {name} failed:\n{p.stderr}")
            sys.exit(2)
    print("  ok\n")


def main() -> int:
    if "--no-rebuild" not in sys.argv:
        rebuild()

    rc, _o, err = run(FIXTURE, with_vars=False)
    if rc != 0:
        print("Fixture setup failed:\n" + err)
        return 2

    # ===================== constraints =====================================
    expect_error(
        "CHECK  balance cannot go negative",
        f"UPDATE accounts SET balance = -1 WHERE account_id = {A1};",
        errno=3819)

    expect_error(
        "CHECK  transaction amount must be > 0",
        f"""INSERT INTO transactions (reference_no, account_id, txn_type, amount, balance_after)
            VALUES ('TXNVERIFY0000000001', {A1}, 'DEPOSIT', 0, 0);""",
        errno=3819)

    expect_error(
        "CHECK  transfer to the same account is rejected",
        f"""INSERT INTO transfers (transfer_ref, from_account_id, to_account_id, amount)
            VALUES ('TRFVERIFY00000001', {A1}, {A1}, 100);""",
        errno=3819)

    expect_error(
        "CHECK  customer must be born on/before the cut-off",
        """INSERT INTO customers (customer_code, first_name, last_name, date_of_birth,
                                  email, phone, address_line1, city, state, pincode)
           VALUES ('VERBABY001','Too','Young','2020-01-01','baby@example.com','9800000099',
                   'x','Bengaluru','Karnataka','560001');""",
        errno=3819)

    expect_error(
        "CHECK  malformed IFSC is rejected",
        """INSERT INTO branches (branch_code, branch_name, ifsc_code, address_line1, city,
                                 state, pincode, phone, opened_date)
           VALUES ('VERBAD','Bad','NOTANIFSC1','x','Bengaluru','Karnataka','560001',
                   '9800000098','2020-01-01');""",
        errno=3819)

    expect_error(
        "CHECK  10-digit phone enforced",
        """INSERT INTO customers (customer_code, first_name, last_name, date_of_birth,
                                  email, phone, address_line1, city, state, pincode)
           VALUES ('VERPHONE01','Bad','Phone','1990-01-01','badphone@example.com','12345',
                   'x','Bengaluru','Karnataka','560001');""",
        errno=3819)

    expect_error(
        "CHECK  VERIFIED customer needs a verification timestamp",
        """INSERT INTO customers (customer_code, first_name, last_name, date_of_birth,
                                  email, phone, address_line1, city, state, pincode, kyc_status)
           VALUES ('VERKYC0001','No','Timestamp','1990-01-01','nokyc@example.com','9800000097',
                   'x','Bengaluru','Karnataka','560001','VERIFIED');""",
        errno=3819)

    expect_error(
        "UNIQUE  duplicate customer email is rejected",
        """INSERT INTO customers (customer_code, first_name, last_name, date_of_birth,
                                  email, phone, address_line1, city, state, pincode)
           VALUES ('VERDUP0001','Dup','Email','1990-01-01','verify.customer@example.com',
                   '9800000096','x','Bengaluru','Karnataka','560001');""",
        errno=1062)

    # ===================== referential integrity ===========================
    expect_error(
        "FK      transaction on a non-existent account is rejected",
        """INSERT INTO transactions (reference_no, account_id, txn_type, amount, balance_after)
           VALUES ('TXNVERIFY0000000002', 999999999, 'DEPOSIT', 100, 100);""",
        errno=1452)

    expect_error(
        "FK      account for a non-existent customer is rejected",
        f"""INSERT INTO accounts (account_number, customer_id, branch_id, account_type_id, opened_date)
            VALUES ('999900009999', 999999999, {BR}, {ST}, '2022-01-01');""",
        errno=1452)

    expect_error(
        "FK      RESTRICT: cannot delete a customer who holds accounts",
        f"DELETE FROM customers WHERE customer_id = {CUST};",
        errno=1451)

    expect_error(
        "FK      RESTRICT: cannot delete a branch with accounts",
        f"DELETE FROM branches WHERE branch_id = {BR};",
        errno=1451)

    # ===================== procedures =======================================
    expect_ok(
        "PROC    deposit 5000 -> balance 5000",
        f"""CALL sp_deposit({A1}, 5000.00, 'BRANCH', 'verify deposit', {EMP}, @r, @b);
            SELECT @b;""",
        want="5000.00")

    expect_error(
        "PROC    deposit of 0 is rejected (errno 5003)",
        f"CALL sp_deposit({A1}, 0, 'BRANCH', 'bad', {EMP}, @r, @b);",
        errno=5003)

    expect_error(
        "PROC    deposit of a negative amount is rejected",
        f"CALL sp_deposit({A1}, -100, 'BRANCH', 'bad', {EMP}, @r, @b);",
        errno=5003)

    expect_error(
        "PROC    deposit into a non-existent account (errno 5001)",
        f"CALL sp_deposit(999999999, 100, 'BRANCH', 'bad', {EMP}, @r, @b);",
        errno=5001)

    expect_ok(
        "PROC    withdraw 1000 -> balance 4000",
        f"""CALL sp_withdraw({A1}, 1000.00, 'ATM', 'verify withdrawal', {EMP}, @r, @b);
            SELECT @b;""",
        want="4000.00")

    expect_error(
        "PROC    withdrawal breaching the 1000 minimum balance is rejected (errno 5004)",
        f"CALL sp_withdraw({A1}, 3500.00, 'ATM', 'too much', {EMP}, @r, @b);",
        errno=5004)

    expect_error(
        "PROC    withdrawal above the 50000 daily limit is rejected (errno 5006)",
        f"""CALL sp_deposit({A1}, 200000.00, 'BRANCH', 'top up', {EMP}, @r, @b);
            CALL sp_withdraw({A1}, 60000.00, 'ATM', 'over limit', {EMP}, @r, @b);""",
        errno=5006)

    expect_ok(
        "PROC    transfer 2000 A1 -> A2 moves both balances",
        f"""CALL sp_transfer_funds({A1}, {A2}, 2000.00, 'verify transfer', {EMP}, @tr, @fb, @tb);
            SELECT CONCAT(@fb, '|', @tb);""",
        want="202000.00|2000.00")

    expect_error(
        "PROC    transfer to the same account is rejected (errno 5005)",
        f"CALL sp_transfer_funds({A1}, {A1}, 100, 'self', {EMP}, @tr, @fb, @tb);",
        errno=5005)

    expect_error(
        "PROC    transfer larger than the balance is rejected (errno 5004)",
        f"CALL sp_transfer_funds({A2}, {A1}, 99999999, 'too much', {EMP}, @tr, @fb, @tb);",
        errno=5004)

    expect_ok(
        "PROC    a transfer writes exactly 2 ledger legs",
        f"""SELECT COUNT(*) FROM transactions
            WHERE transfer_id = (SELECT transfer_id FROM transfers
                                 WHERE from_account_id = {A1} AND amount = 2000.00
                                 ORDER BY transfer_id DESC LIMIT 1);""",
        want="2")

    # ===================== atomicity =======================================
    # The failed transfer above must have left NOTHING behind: no orphan parent
    # row in `transfers`, no single ledger leg. This is the partial-transfer
    # test -- the whole reason the procedure owns a transaction.
    expect_ok(
        "ACID    a failed transfer leaves no PENDING parent row",
        "SELECT COUNT(*) FROM transfers WHERE status = 'PENDING';",
        want="0")

    expect_ok(
        "ACID    every transfer has exactly two ledger legs",
        """SELECT COUNT(*) FROM (
               SELECT transfer_id FROM transactions WHERE transfer_id IS NOT NULL
               GROUP BY transfer_id HAVING COUNT(*) <> 2) x;""",
        want="0")

    expect_ok(
        "ACID    stored balances reconcile with the ledger (no discrepancies)",
        "SELECT COUNT(*) FROM vw_account_balance_check WHERE discrepancy <> 0;",
        want="0")

    # ===================== ledger immutability =============================
    expect_error(
        "TRIGGER ledger row cannot be UPDATEd (errno 5100)",
        f"UPDATE transactions SET amount = 1 WHERE account_id = {A1} LIMIT 1;",
        errno=5100)

    expect_error(
        "TRIGGER ledger row cannot be DELETEd (errno 5101)",
        f"DELETE FROM transactions WHERE account_id = {A1} LIMIT 1;",
        errno=5101)

    # ===================== audit ===========================================
    expect_ok(
        "TRIGGER balance changes were written to audit_logs",
        f"""SELECT IF(COUNT(*) > 0, 'yes', 'no') FROM audit_logs
            WHERE table_name = 'accounts' AND record_id = {A1} AND action = 'UPDATE';""",
        want="yes")

    expect_ok(
        "TRIGGER audit rows capture old and new balance as JSON",
        f"""SELECT IF(JSON_EXTRACT(old_values,'$.balance') IS NOT NULL
                   AND JSON_EXTRACT(new_values,'$.balance') IS NOT NULL, 'yes','no')
            FROM audit_logs WHERE table_name='accounts' AND record_id = {A1}
              AND action='UPDATE' ORDER BY audit_id DESC LIMIT 1;""",
        want="yes")

    expect_ok(
        "TRIGGER @app_user attribution is honoured",
        f"""SET @app_user = 'EMP-VERIFY';
            CALL sp_deposit({A1}, 10.00, 'BRANCH', 'attribution test', {EMP}, @r, @b);
            SELECT changed_by FROM audit_logs WHERE table_name='accounts'
             AND record_id = {A1} ORDER BY audit_id DESC LIMIT 1;""",
        want="EMP-VERIFY")

    # ===================== account closure =================================
    expect_error(
        "PROC    cannot close an account holding a balance (errno 5007)",
        f"CALL sp_close_account({A2}, {EMP});",
        errno=5007)

    # ===================== views ===========================================
    for view in ("vw_customer_account_summary", "vw_transaction_summary",
                 "vw_branch_performance", "vw_daily_transaction_stats",
                 "vw_account_balance_check"):
        expect_ok(f"VIEW    {view} is queryable",
                  f"SELECT COUNT(*) FROM {view};")

    expect_ok(
        "VIEW    no view leaks employees.password_hash",
        """SELECT COUNT(*) FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'password_hash'
             AND TABLE_NAME IN (SELECT TABLE_NAME FROM information_schema.VIEWS
                                WHERE TABLE_SCHEMA = DATABASE());""",
        want="0")

    # ===================== report ==========================================
    print()
    for line in PASS:
        print(f"  PASS  {line}")
    for line in FAIL:
        print(f"  FAIL  {line}")
    print()
    print(f"  {len(PASS)} passed, {len(FAIL)} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
