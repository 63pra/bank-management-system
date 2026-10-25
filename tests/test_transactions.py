"""Deposits, withdrawals and transfers -- positive and negative cases."""

from decimal import Decimal

import pytest

from app.services import transaction_service as txn
from app.utils.errors import BusinessRuleError, NotFoundError, ValidationError


# =============================================================================
#  Deposit
# =============================================================================
def test_deposit_increases_balance(make_customer, make_account, balance_of, employee):
    acct = make_account(make_customer(), 5000)
    result = txn.deposit(acct, 1500, "BRANCH", "test", employee)
    assert result["balance_after"] == Decimal("6500.00")
    assert balance_of(acct) == Decimal("6500.00")


def test_deposit_writes_a_ledger_row_with_a_reference(make_customer, make_account, employee):
    acct = make_account(make_customer(), 1000)
    result = txn.deposit(acct, 100, "ATM", "ref test", employee)
    assert result["reference_no"].startswith("TXN")
    found = txn.get_by_reference(result["reference_no"])
    assert found["txn_type"] == "DEPOSIT"
    assert found["amount"] == Decimal("100.00")


@pytest.mark.parametrize("amount", [0, -1, -10000, "0", "-0.01"])
def test_deposit_rejects_non_positive_amounts(make_customer, make_account, employee, amount):
    acct = make_account(make_customer(), 1000)
    with pytest.raises(ValidationError):
        txn.deposit(acct, amount, "BRANCH", None, employee)


@pytest.mark.parametrize("amount", ["abc", None, "", "1e9999", "10; DROP TABLE accounts"])
def test_deposit_rejects_non_numeric_amounts(make_customer, make_account, employee, amount):
    acct = make_account(make_customer(), 1000)
    with pytest.raises(ValidationError):
        txn.deposit(acct, amount, "BRANCH", None, employee)


def test_deposit_into_unknown_account_is_404(employee):
    with pytest.raises(NotFoundError):
        txn.deposit(99999999, 100, "BRANCH", None, employee)


def test_deposit_into_frozen_account_is_refused(make_customer, make_account, employee):
    acct = make_account(make_customer(), 5000, status="FROZEN")
    with pytest.raises(BusinessRuleError):
        txn.deposit(acct, 100, "BRANCH", None, employee)


def test_deposit_precision_is_exact_over_many_small_amounts(
        make_customer, make_account, balance_of, employee):
    """0.10 x 10 must be exactly 1.00. This is the test that fails if money is
    ever stored as FLOAT/DOUBLE instead of DECIMAL."""
    acct = make_account(make_customer(), 1000)
    for _ in range(10):
        txn.deposit(acct, "0.10", "ONLINE", None, employee)
    assert balance_of(acct) == Decimal("1001.00")


# =============================================================================
#  Withdrawal
# =============================================================================
def test_withdrawal_decreases_balance(make_customer, make_account, balance_of, employee):
    acct = make_account(make_customer(), 5000)
    result = txn.withdraw(acct, 2000, "ATM", None, employee)
    assert result["balance_after"] == Decimal("3000.00")
    assert balance_of(acct) == Decimal("3000.00")


def test_withdrawal_beyond_balance_is_refused(make_customer, make_account,
                                              balance_of, employee):
    acct = make_account(make_customer(), 5000)
    with pytest.raises(BusinessRuleError, match="(?i)balance is lower"):
        txn.withdraw(acct, 99999, "ATM", None, employee)
    assert balance_of(acct) == Decimal("5000.00")     # nothing moved


def test_withdrawal_breaching_the_minimum_balance_is_refused(
        make_customer, make_account, balance_of, employee):
    """SAVINGS requires 1000. Withdrawing 4500 from 5000 leaves 500 -- legal for
    the CHECK (balance >= 0) but illegal for the product."""
    acct = make_account(make_customer(), 5000, type_code="SAVINGS")
    with pytest.raises(BusinessRuleError, match="(?i)minimum balance"):
        txn.withdraw(acct, 4500, "ATM", None, employee)
    assert balance_of(acct) == Decimal("5000.00")


def test_withdrawal_down_to_exactly_the_minimum_is_allowed(
        make_customer, make_account, balance_of, employee):
    acct = make_account(make_customer(), 5000, type_code="SAVINGS")
    txn.withdraw(acct, 4000, "ATM", None, employee)
    assert balance_of(acct) == Decimal("1000.00")


def test_salary_account_may_be_emptied(make_customer, make_account, balance_of, employee):
    """SALARY has a zero minimum, so the same withdrawal that fails on SAVINGS
    must succeed here. Proves the rule comes from account_types, not a constant."""
    acct = make_account(make_customer(), 5000, type_code="SALARY")
    txn.withdraw(acct, 5000, "ATM", None, employee)
    assert balance_of(acct) == Decimal("0.00")


def test_daily_withdrawal_limit_is_enforced(make_customer, make_account, employee):
    """SAVINGS allows 50,000 a day."""
    acct = make_account(make_customer(), 200000, type_code="SALARY")
    txn.withdraw(acct, 60000, "ATM", None, employee)      # SALARY allows 100k
    with pytest.raises(BusinessRuleError, match="(?i)daily"):
        txn.withdraw(acct, 60000, "ATM", None, employee)  # cumulative 120k > 100k


def test_withdrawal_from_unknown_account_is_404(employee):
    with pytest.raises(NotFoundError):
        txn.withdraw(99999999, 100, "ATM", None, employee)


# =============================================================================
#  Transfer -- the ACID cases
# =============================================================================
def test_transfer_moves_money_both_ways(make_customer, make_account, balance_of, employee):
    cust = make_customer()
    a = make_account(cust, 10000, type_code="SALARY")
    b = make_account(cust, 2000, type_code="SALARY")

    result = txn.transfer(a, b, 3000, "test transfer", employee)

    assert balance_of(a) == Decimal("7000.00")
    assert balance_of(b) == Decimal("5000.00")
    assert result["transfer_ref"].startswith("TRF")


def test_transfer_writes_exactly_two_ledger_legs(make_customer, make_account, employee):
    from app.database import db
    cust = make_customer()
    a = make_account(cust, 10000, type_code="SALARY")
    b = make_account(cust, 0, type_code="SALARY")

    ref = txn.transfer(a, b, 2500, None, employee)["transfer_ref"]
    legs = db.query(
        """SELECT t.txn_type, t.amount, t.account_id
             FROM transactions t
             JOIN transfers tr ON tr.transfer_id = t.transfer_id
            WHERE tr.transfer_ref = %s
            ORDER BY t.txn_type""", (ref,))

    assert len(legs) == 2
    assert {l["txn_type"] for l in legs} == {"TRANSFER_IN", "TRANSFER_OUT"}
    assert all(l["amount"] == Decimal("2500.00") for l in legs)
    assert {l["account_id"] for l in legs} == {a, b}


def test_transfer_to_the_same_account_is_refused(make_customer, make_account, employee):
    acct = make_account(make_customer(), 10000, type_code="SALARY")
    with pytest.raises(ValidationError):
        txn.transfer(acct, acct, 100, None, employee)


def test_transfer_with_insufficient_funds_changes_nothing(
        make_customer, make_account, balance_of, employee):
    """THE ROLLBACK TEST. The procedure has already inserted the `transfers`
    parent row and debited the source before it can fail on the credit path, so
    if the transaction were not atomic there would be an orphan PENDING row and
    a debited account. Both are checked."""
    from app.database import db
    cust = make_customer()
    a = make_account(cust, 5000, type_code="SALARY")
    b = make_account(cust, 1000, type_code="SALARY")

    pending_before = db.query_one(
        "SELECT COUNT(*) n FROM transfers WHERE status='PENDING'")["n"]
    transfers_before = db.query_one("SELECT COUNT(*) n FROM transfers")["n"]
    legs_before = db.query_one(
        "SELECT COUNT(*) n FROM transactions WHERE transfer_id IS NOT NULL")["n"]

    with pytest.raises(BusinessRuleError):
        txn.transfer(a, b, 999999, None, employee)

    assert balance_of(a) == Decimal("5000.00")        # source untouched
    assert balance_of(b) == Decimal("1000.00")        # destination untouched
    assert db.query_one("SELECT COUNT(*) n FROM transfers")["n"] == transfers_before
    assert db.query_one(
        "SELECT COUNT(*) n FROM transfers WHERE status='PENDING'")["n"] == pending_before
    assert db.query_one(
        "SELECT COUNT(*) n FROM transactions WHERE transfer_id IS NOT NULL"
    )["n"] == legs_before


def test_transfer_to_unknown_account_changes_nothing(
        make_customer, make_account, balance_of, employee):
    a = make_account(make_customer(), 10000, type_code="SALARY")
    with pytest.raises(NotFoundError):
        txn.transfer(a, 99999999, 100, None, employee)
    assert balance_of(a) == Decimal("10000.00")


def test_transfer_into_a_frozen_account_changes_nothing(
        make_customer, make_account, balance_of, employee):
    cust = make_customer()
    a = make_account(cust, 10000, type_code="SALARY")
    b = make_account(cust, 1000, type_code="SALARY", status="FROZEN")
    with pytest.raises(BusinessRuleError):
        txn.transfer(a, b, 500, None, employee)
    assert balance_of(a) == Decimal("10000.00")
    assert balance_of(b) == Decimal("1000.00")


def test_transfer_conserves_money(make_customer, make_account, balance_of, employee):
    """Whatever else happens, the two balances must still sum to the same total."""
    cust = make_customer()
    a = make_account(cust, 8000, type_code="SALARY")
    b = make_account(cust, 3000, type_code="SALARY")
    before = balance_of(a) + balance_of(b)

    txn.transfer(a, b, 1234.56, None, employee)

    assert balance_of(a) + balance_of(b) == before


@pytest.mark.parametrize("amount", [0, -100, "abc", None])
def test_transfer_rejects_bad_amounts(make_customer, make_account, employee, amount):
    cust = make_customer()
    a = make_account(cust, 10000, type_code="SALARY")
    b = make_account(cust, 0, type_code="SALARY")
    with pytest.raises(ValidationError):
        txn.transfer(a, b, amount, None, employee)


# =============================================================================
#  History
# =============================================================================
def test_history_filters_by_type(make_customer, make_account, employee):
    acct = make_account(make_customer(), 10000, type_code="SALARY")
    txn.deposit(acct, 500, "BRANCH", None, employee)
    txn.withdraw(acct, 200, "ATM", None, employee)

    deposits, total = txn.history(acct, txn_type="DEPOSIT")
    assert total >= 2                                  # opening + the 500
    assert all(r["txn_type"] == "DEPOSIT" for r in deposits)


def test_history_rejects_an_unknown_sort_column(make_customer, make_account):
    """The allow-list in validators.safe_sort is the only thing standing between
    a query parameter and a string-built ORDER BY."""
    acct = make_account(make_customer(), 1000)
    with pytest.raises(ValidationError):
        txn.history(acct, sort_by="amount; DROP TABLE transactions")


def test_history_of_unknown_account_is_404():
    with pytest.raises(NotFoundError):
        txn.history(99999999)
