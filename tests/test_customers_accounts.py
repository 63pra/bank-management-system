"""Customer and account lifecycle."""

from decimal import Decimal

import pytest

from app.services import account_service, customer_service
from app.utils.errors import BusinessRuleError, NotFoundError, ValidationError

VALID = {
    "first_name": "Asha", "last_name": "Menon", "date_of_birth": "1994-07-11",
    "email": "asha.menon.test@example.com", "phone": "9812345670",
    "address_line1": "12 Residency Road", "city": "Bengaluru",
    "state": "Karnataka", "pincode": "560025",
}


def _payload(**overrides):
    data = dict(VALID)
    data.update(overrides)
    return data


# =============================================================================
#  Customer creation
# =============================================================================
def test_create_customer_assigns_a_code_and_pending_kyc(ctx, employee):
    c = customer_service.create(_payload(email="c1.test@example.com",
                                         phone="9812345671"), employee)
    assert c["customer_code"].startswith("CUST")
    assert c["kyc_status"] == "PENDING"      # never verified on creation
    assert c["status"] == "ACTIVE"


def test_create_customer_normalises_email_and_phone(ctx, employee):
    c = customer_service.create(_payload(email="  MiXeD.Case@Example.COM ",
                                         phone="+91 98123-45672"), employee)
    assert c["email"] == "mixed.case@example.com"
    assert c["phone"] == "9812345672"


@pytest.mark.parametrize("field,value", [
    ("email", "not-an-email"),
    ("phone", "123"),
    ("pincode", "0560001"),
    ("date_of_birth", "2015-01-01"),      # under 18
    ("date_of_birth", "not-a-date"),
])
def test_create_customer_rejects_bad_fields(ctx, employee, field, value):
    # Build the payload with unique-but-valid identity fields FIRST, then apply
    # the one bad field. Setting them the other way round in a single dict
    # literal silently overwrote the bad value when field == "phone", so that
    # case was asserting nothing.
    data = _payload(email=f"bad.{field}.{abs(hash(value)) % 9999}@example.com",
                    phone=f"98{abs(hash(value)) % 100000000:08d}")
    data[field] = value
    with pytest.raises(ValidationError):
        customer_service.create(data, employee)


@pytest.mark.parametrize("missing", ["first_name", "last_name", "email", "phone",
                                     "date_of_birth", "city", "state", "pincode"])
def test_create_customer_requires_mandatory_fields(ctx, employee, missing):
    data = _payload(email="req.test@example.com", phone="9812345673")
    data.pop(missing)
    with pytest.raises(ValidationError):
        customer_service.create(data, employee)


def test_duplicate_email_is_a_business_error_not_a_crash(ctx, employee):
    customer_service.create(_payload(email="dupe.test@example.com",
                                     phone="9812345674"), employee)
    with pytest.raises(BusinessRuleError, match="(?i)email"):
        customer_service.create(_payload(email="dupe.test@example.com",
                                         phone="9812345675"), employee)


def test_age_is_derived_not_stored(ctx, employee):
    """customers has no `age` column -- it would go stale. The view computes it."""
    from app.database import db
    c = customer_service.create(_payload(email="age.test@example.com",
                                         phone="9812345676"), employee)
    assert c["age"] >= 18
    cols = db.query(
        """SELECT COLUMN_NAME FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME='customers'""")
    names = {c["COLUMN_NAME"] for c in cols}
    assert "age" not in names
    assert "full_name" not in names


def test_get_unknown_customer_is_404(ctx):
    with pytest.raises(NotFoundError):
        customer_service.get(99999999)


# =============================================================================
#  KYC and deletion
# =============================================================================
def test_setting_kyc_verified_stamps_the_timestamp(ctx, make_customer, employee):
    cust = make_customer(verified=False)
    updated = customer_service.set_kyc(cust, "VERIFIED", employee)
    assert updated["kyc_status"] == "VERIFIED"
    assert updated["kyc_verified_at"] is not None


def test_delete_is_refused_while_accounts_exist(ctx, make_customer, make_account,
                                                employee):
    cust = make_customer()
    make_account(cust, 1000)
    with pytest.raises(BusinessRuleError):
        customer_service.delete(cust, employee)


def test_delete_succeeds_for_a_customer_with_no_accounts(ctx, make_customer, employee):
    cust = make_customer()
    assert customer_service.delete(cust, employee)["deleted"] is True
    with pytest.raises(NotFoundError):
        customer_service.get(cust)


# =============================================================================
#  Account opening
# =============================================================================
def test_open_account_requires_verified_kyc(ctx, make_customer, branch_id, employee):
    cust = make_customer(verified=False)
    with pytest.raises(BusinessRuleError, match="(?i)kyc"):
        account_service.create({"customer_id": cust, "branch_id": branch_id,
                                "account_type": "SAVINGS",
                                "initial_deposit": 5000}, employee)


def test_open_account_with_verified_kyc_succeeds(ctx, make_customer, branch_id, employee):
    cust = make_customer(verified=True)
    acct = account_service.create({"customer_id": cust, "branch_id": branch_id,
                                   "account_type": "SAVINGS",
                                   "initial_deposit": 5000}, employee)
    assert acct["current_balance"] == Decimal("5000.00")
    assert len(acct["account_number"]) == 12
    assert acct["account_status"] == "ACTIVE"


def test_opening_deposit_appears_in_the_ledger(ctx, make_customer, branch_id, employee):
    """The opening balance goes through sp_deposit, not straight into
    accounts.balance -- otherwise the reconciliation view would break."""
    from app.services import transaction_service as txn
    cust = make_customer()
    acct = account_service.create({"customer_id": cust, "branch_id": branch_id,
                                   "account_type": "SAVINGS",
                                   "initial_deposit": 7500}, employee)
    rows, total = txn.history(acct["account_id"])
    assert total == 1
    assert rows[0]["txn_type"] == "DEPOSIT"
    assert rows[0]["amount"] == Decimal("7500.00")


def test_opening_below_the_product_minimum_is_refused(ctx, make_customer, branch_id,
                                                      employee):
    cust = make_customer()
    with pytest.raises(BusinessRuleError, match="(?i)minimum|least"):
        account_service.create({"customer_id": cust, "branch_id": branch_id,
                                "account_type": "CURRENT",
                                "initial_deposit": 100}, employee)


def test_open_account_for_unknown_customer_is_404(ctx, branch_id, employee):
    with pytest.raises(NotFoundError):
        account_service.create({"customer_id": 99999999, "branch_id": branch_id,
                                "account_type": "SAVINGS"}, employee)


def test_account_numbers_are_unique(ctx, make_customer, branch_id, employee):
    cust = make_customer()
    numbers = {account_service.create(
        {"customer_id": cust, "branch_id": branch_id,
         "account_type": "SALARY", "initial_deposit": 1000},
        employee)["account_number"] for _ in range(5)}
    assert len(numbers) == 5


# =============================================================================
#  Account status and closure
# =============================================================================
def test_freeze_and_reactivate(ctx, make_customer, make_account, employee):
    acct = make_account(make_customer(), 5000)
    assert account_service.set_status(acct, "FROZEN", employee)["account_status"] == "FROZEN"
    assert account_service.set_status(acct, "ACTIVE", employee)["account_status"] == "ACTIVE"


def test_account_with_a_balance_cannot_be_closed(ctx, make_customer, make_account,
                                                 employee):
    acct = make_account(make_customer(), 5000, type_code="SALARY")
    with pytest.raises(BusinessRuleError, match="(?i)balance|empty"):
        account_service.close(acct, employee)


def test_empty_account_can_be_closed(ctx, make_customer, make_account, employee):
    from app.services import transaction_service as txn
    acct = make_account(make_customer(), 5000, type_code="SALARY")
    txn.withdraw(acct, 5000, "BRANCH", "emptying", employee)
    assert account_service.close(acct, employee)["account_status"] == "CLOSED"


def test_closed_account_cannot_be_reopened(ctx, make_customer, make_account, employee):
    from app.services import transaction_service as txn
    acct = make_account(make_customer(), 3000, type_code="SALARY")
    txn.withdraw(acct, 3000, "BRANCH", None, employee)
    account_service.close(acct, employee)
    with pytest.raises(BusinessRuleError):
        account_service.set_status(acct, "ACTIVE", employee)
