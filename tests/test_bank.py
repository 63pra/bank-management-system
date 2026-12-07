# Run seed.py before running these tests: python seed.py && pytest
import sys
from datetime import date

import pytest

sys.path.insert(0, ".")
import bank
from bank import BankError

admin = bank.login("admin@bmsbank.com", "Password@123")
teller = bank.login("teller@bmsbank.com", "Password@123")


def new_customer(phone):
    cid = bank.add_customer({"first_name": "Test", "last_name": "User", "dob": date(1999, 5, 1),
                             "email": f"test{phone}@mail.com", "phone": phone, "city": "Pune"}, admin)
    bank.set_kyc(cid, "VERIFIED", admin)
    return cid


def test_wrong_password():
    with pytest.raises(BankError):
        bank.login("admin@bmsbank.com", "wrong")


def test_customer_under_18():
    with pytest.raises(BankError):
        bank.add_customer({"first_name": "A", "last_name": "B", "dob": date.today(),
                           "email": "kid@mail.com", "phone": "9000000001", "city": "Pune"}, admin)


def test_account_needs_kyc():
    cid = bank.add_customer({"first_name": "No", "last_name": "Kyc", "dob": date(1990, 1, 1),
                             "email": "nokyc@mail.com", "phone": "9000000002", "city": "Pune"}, admin)
    with pytest.raises(BankError):
        bank.open_account(cid, 1, "SAVINGS", 5000, admin)


def test_teller_cannot_change_kyc():
    with pytest.raises(BankError):
        bank.set_kyc(1, "VERIFIED", teller)


def test_deposit_withdraw_and_min_balance():
    acc = bank.open_account(new_customer("9000000003"), 1, "SAVINGS", 5000, admin)
    bank.deposit(acc, 1000, "BRANCH", "", teller)
    ref, balance = bank.withdraw(acc, 2000, "ATM", "", teller)
    assert balance == 4000
    with pytest.raises(BankError):
        bank.withdraw(acc, 3500, "ATM", "", teller)   # would go below 1000 minimum


def test_daily_limit():
    acc = bank.open_account(new_customer("9000000004"), 1, "SAVINGS", 100000, admin)
    bank.withdraw(acc, 40000, "BRANCH", "", teller)
    with pytest.raises(BankError):
        bank.withdraw(acc, 20000, "BRANCH", "", teller)  # 60000 > 50000 limit


def test_transfer():
    a = bank.open_account(new_customer("9000000005"), 1, "SAVINGS", 10000, admin)
    b = bank.open_account(new_customer("9000000006"), 2, "CURRENT", 5000, admin)
    bank.transfer(a, b, 3000, "rent", teller)
    assert bank.get_account(a)["balance"] == 7000
    assert bank.get_account(b)["balance"] == 8000
    with pytest.raises(BankError):
        bank.transfer(a, a, 100, "", teller)


def test_frozen_account_and_close():
    acc = bank.open_account(new_customer("9000000007"), 1, "SALARY", 500, admin)
    bank.change_account_status(acc, "FROZEN", admin)
    with pytest.raises(BankError):
        bank.deposit(acc, 100, "BRANCH", "", teller)
    bank.change_account_status(acc, "ACTIVE", admin)
    with pytest.raises(BankError):
        bank.close_account(acc, admin)                  # balance is not zero
    bank.withdraw(acc, 500, "BRANCH", "", teller)
    bank.close_account(acc, admin)
    assert bank.get_account(acc)["status"] == "CLOSED"


def test_delete_customer_with_account():
    cid = new_customer("9000000008")
    bank.open_account(cid, 1, "SALARY", 0, admin)
    with pytest.raises(BankError):
        bank.delete_customer(cid, admin)


def test_reports_run():
    for name in bank.REPORTS:
        bank.run_report(name)
    assert bank.dashboard_numbers()["customers"] > 0
