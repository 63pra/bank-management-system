"""Database-level guarantees.

Every test here bypasses the service layer and issues raw SQL, because the
point is to prove the DATABASE enforces these rules -- not that Python
remembers to check them.
"""

from decimal import Decimal

import pytest

from app.database import db
from app.utils.errors import BusinessRuleError, ValidationError


# =============================================================================
#  CHECK constraints
# =============================================================================
def test_balance_cannot_go_negative(make_customer, make_account):
    acct = make_account(make_customer(), 1000)
    with pytest.raises(ValidationError):
        db.execute("UPDATE accounts SET balance = -1 WHERE account_id = %s", (acct,))


def test_transaction_amount_must_be_positive(make_customer, make_account):
    acct = make_account(make_customer(), 1000)
    with pytest.raises(ValidationError):
        db.execute(
            """INSERT INTO transactions (reference_no, account_id, txn_type,
                                         amount, balance_after)
               VALUES ('TXNTEST00000000CHK1', %s, 'DEPOSIT', 0, 1000)""", (acct,))


def test_transfer_to_self_is_rejected_by_the_schema(make_customer, make_account):
    acct = make_account(make_customer(), 1000)
    with pytest.raises(ValidationError):
        db.execute(
            """INSERT INTO transfers (transfer_ref, from_account_id, to_account_id, amount)
               VALUES ('TRFTESTCHK0000001', %s, %s, 100)""", (acct, acct))


def test_customer_email_must_be_unique(make_customer):
    cid = make_customer()
    email = db.query_one("SELECT email FROM customers WHERE customer_id=%s",
                         (cid,))["email"]
    with pytest.raises(BusinessRuleError):
        db.execute(
            """INSERT INTO customers (customer_code, first_name, last_name,
                    date_of_birth, email, phone, address_line1, city, state, pincode)
               VALUES ('TDUP000001','Dup','Email','1990-01-01',%s,'9111111111',
                       'x','Bengaluru','Karnataka','560001')""", (email,))


def test_malformed_phone_is_rejected():
    with pytest.raises(ValidationError):
        db.execute(
            """INSERT INTO customers (customer_code, first_name, last_name,
                    date_of_birth, email, phone, address_line1, city, state, pincode)
               VALUES ('TBAD000001','Bad','Phone','1990-01-01',
                       'badphone@test.example.com','123','x','Bengaluru',
                       'Karnataka','560001')""")


def test_verified_customer_requires_a_verification_timestamp():
    with pytest.raises(ValidationError):
        db.execute(
            """INSERT INTO customers (customer_code, first_name, last_name,
                    date_of_birth, email, phone, address_line1, city, state,
                    pincode, kyc_status)
               VALUES ('TKYC000001','No','Stamp','1990-01-01',
                       'nokycstamp@test.example.com','9222222222','x','Bengaluru',
                       'Karnataka','560001','VERIFIED')""")


# =============================================================================
#  Referential integrity
# =============================================================================
def test_transaction_needs_a_real_account():
    with pytest.raises(ValidationError):
        db.execute(
            """INSERT INTO transactions (reference_no, account_id, txn_type,
                                         amount, balance_after)
               VALUES ('TXNTEST00000000FK01', 88888888, 'DEPOSIT', 100, 100)""")


def test_account_needs_a_real_customer(branch_id):
    with pytest.raises(ValidationError):
        db.execute(
            """INSERT INTO accounts (account_number, customer_id, branch_id,
                                     account_type_id, opened_date)
               VALUES ('999988887777', 88888888, %s, 1, '2024-01-01')""", (branch_id,))


def test_customer_holding_accounts_cannot_be_deleted(make_customer, make_account):
    """ON DELETE RESTRICT. The DELETE is genuinely attempted -- this is not a
    Python guard being tested."""
    cust = make_customer()
    make_account(cust, 1000)
    with pytest.raises(BusinessRuleError):
        db.execute("DELETE FROM customers WHERE customer_id = %s", (cust,))
    assert db.query_one("SELECT 1 AS x FROM customers WHERE customer_id=%s", (cust,))


def test_branch_with_accounts_cannot_be_deleted(make_customer, make_account, branch_id):
    make_account(make_customer(), 1000)
    with pytest.raises(BusinessRuleError):
        db.execute("DELETE FROM branches WHERE branch_id = %s", (branch_id,))


def test_customer_without_accounts_can_be_deleted(make_customer):
    """The other side of the rule: RESTRICT must not block a legitimate delete."""
    cust = make_customer()
    db.execute("DELETE FROM customers WHERE customer_id = %s", (cust,))
    assert db.query_one("SELECT 1 AS x FROM customers WHERE customer_id=%s",
                        (cust,)) is None


def test_deleting_a_customer_cascades_to_beneficiaries(make_customer):
    """CASCADE is correct here and nowhere else: a payee list holds no money
    history and is meaningless without its owner."""
    cust = make_customer()
    db.execute(
        """INSERT INTO beneficiaries (customer_id, beneficiary_name,
                beneficiary_account_number, beneficiary_ifsc)
           VALUES (%s, 'Payee', '123456789012', 'HDFC0001234')""", (cust,))
    assert db.query_one(
        "SELECT COUNT(*) n FROM beneficiaries WHERE customer_id=%s", (cust,))["n"] == 1

    db.execute("DELETE FROM customers WHERE customer_id = %s", (cust,))
    assert db.query_one(
        "SELECT COUNT(*) n FROM beneficiaries WHERE customer_id=%s", (cust,))["n"] == 0


# =============================================================================
#  Ledger immutability (triggers)
# =============================================================================
def test_ledger_rows_cannot_be_updated(make_customer, make_account, employee):
    from app.services import transaction_service as txn
    acct = make_account(make_customer(), 1000)
    txn.deposit(acct, 100, "BRANCH", None, employee)
    with pytest.raises(BusinessRuleError, match="(?i)append-only"):
        db.execute("UPDATE transactions SET amount = 1 WHERE account_id = %s LIMIT 1",
                   (acct,))


def test_ledger_rows_cannot_be_deleted(make_customer, make_account, employee):
    from app.services import transaction_service as txn
    acct = make_account(make_customer(), 1000)
    txn.deposit(acct, 100, "BRANCH", None, employee)
    with pytest.raises(BusinessRuleError, match="(?i)append-only|deleted"):
        db.execute("DELETE FROM transactions WHERE account_id = %s LIMIT 1", (acct,))


# =============================================================================
#  Audit triggers
# =============================================================================
def test_balance_change_is_audited(make_customer, make_account, employee):
    from app.services import transaction_service as txn
    acct = make_account(make_customer(), 1000)
    txn.deposit(acct, 250, "BRANCH", None, employee)

    row = db.query_one(
        """SELECT old_values, new_values, changed_by FROM audit_logs
            WHERE table_name='accounts' AND record_id=%s AND action='UPDATE'
            ORDER BY audit_id DESC LIMIT 1""", (acct,))
    assert row is not None
    assert row["changed_by"] == employee["employee_code"]


def test_kyc_change_is_audited(make_customer):
    cust = make_customer(verified=False)
    db.execute_as(
        """UPDATE customers SET kyc_status='VERIFIED', kyc_verified_at=NOW()
            WHERE customer_id=%s""", (cust,), actor="EMP-TEST")
    row = db.query_one(
        """SELECT changed_by FROM audit_logs WHERE table_name='customers'
            AND record_id=%s ORDER BY audit_id DESC LIMIT 1""", (cust,))
    assert row and row["changed_by"] == "EMP-TEST"


def test_ordinary_contact_edits_are_not_audited(make_customer):
    """The trigger fires only on KYC/status. Logging every field change would
    be noise, and updated_at already covers it."""
    cust = make_customer()
    before = db.query_one(
        "SELECT COUNT(*) n FROM audit_logs WHERE table_name='customers' AND record_id=%s",
        (cust,))["n"]
    db.execute("UPDATE customers SET city='Mumbai' WHERE customer_id=%s", (cust,))
    after = db.query_one(
        "SELECT COUNT(*) n FROM audit_logs WHERE table_name='customers' AND record_id=%s",
        (cust,))["n"]
    assert after == before


# =============================================================================
#  Reconciliation -- the whole-system integrity proof
# =============================================================================
def test_every_balance_reconciles_with_the_ledger():
    assert db.query_one(
        "SELECT COUNT(*) n FROM vw_account_balance_check WHERE discrepancy <> 0")["n"] == 0


def test_every_transfer_has_exactly_two_legs():
    assert db.query_one("""
        SELECT COUNT(*) n FROM (
            SELECT transfer_id FROM transactions WHERE transfer_id IS NOT NULL
            GROUP BY transfer_id HAVING COUNT(*) <> 2) x""")["n"] == 0


def test_transfer_legs_always_cancel():
    assert db.query_one("""
        SELECT COUNT(*) n FROM (
            SELECT transfer_id FROM transactions WHERE transfer_id IS NOT NULL
            GROUP BY transfer_id
            HAVING SUM(CASE WHEN txn_type='TRANSFER_IN' THEN amount ELSE -amount END) <> 0
        ) x""")["n"] == 0


def test_no_transfer_is_left_pending():
    assert db.query_one(
        "SELECT COUNT(*) n FROM transfers WHERE status='PENDING'")["n"] == 0
