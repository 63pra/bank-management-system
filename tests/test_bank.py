# run "python seed.py" before "pytest"
import sys
from datetime import date

import pytest

sys.path.insert(0, ".")
import bank

admin = bank.login("admin@bmsbank.com", "Password@123")
teller = bank.login("teller@bmsbank.com", "Password@123")


def new_customer(phone, kyc="VERIFIED", dob=date(1999, 5, 1)):
    cid = bank.add_customer({"first_name": "Test", "last_name": "User", "dob": dob,
                             "email": f"test{phone}@mail.com", "phone": phone, "city": "Pune"}, admin)
    bank.set_kyc(cid, kyc, admin)
    return cid


def new_account(phone, acc_type, deposit):
    return bank.open_account(new_customer(phone), 1, acc_type, deposit, admin)


def money(txn_type, acc, amount):
    return bank.cash_transaction(txn_type, acc, amount, "BRANCH", "", teller)[1]


def test_wrong_password():
    with pytest.raises(bank.BankError):
        bank.login("admin@bmsbank.com", "wrong")


def test_customer_under_18():
    with pytest.raises(bank.BankError):
        new_customer("9000000001", dob=date.today())


def test_account_needs_kyc():
    with pytest.raises(bank.BankError):
        bank.open_account(new_customer("9000000002", "PENDING"), 1, "SAVINGS", 5000, admin)


def test_teller_cannot_change_kyc():
    with pytest.raises(bank.BankError):
        bank.set_kyc(1, "VERIFIED", teller)


def test_minimum_balance():
    acc = new_account("9000000003", "SAVINGS", 5000)
    money("DEPOSIT", acc, 1000)
    assert money("WITHDRAWAL", acc, 2000) == 4000
    with pytest.raises(bank.BankError):
        money("WITHDRAWAL", acc, 3500)  # would go below 1000


def test_daily_limit():
    acc = new_account("9000000004", "SAVINGS", 100000)
    money("WITHDRAWAL", acc, 40000)
    with pytest.raises(bank.BankError):
        money("WITHDRAWAL", acc, 20000)  # 60000 is more than 50000 limit


def test_transfer():
    a = new_account("9000000005", "SAVINGS", 10000)
    b = new_account("9000000006", "CURRENT", 5000)
    bank.transfer(a, b, 3000, "rent", teller)
    assert bank.get_account(a)["balance"] == 7000
    assert bank.get_account(b)["balance"] == 8000
    with pytest.raises(bank.BankError):
        bank.transfer(a, a, 100, "", teller)


def test_frozen_and_closed_account():
    acc = new_account("9000000007", "SALARY", 500)
    bank.change_account_status(acc, "FROZEN", admin)
    with pytest.raises(bank.BankError):
        money("DEPOSIT", acc, 100)
    bank.change_account_status(acc, "ACTIVE", admin)
    with pytest.raises(bank.BankError):
        bank.change_account_status(acc, "CLOSED", admin)  # balance is not zero
    money("WITHDRAWAL", acc, 500)
    bank.change_account_status(acc, "CLOSED", admin)
    assert bank.get_account(acc)["status"] == "CLOSED"


def test_cannot_delete_customer_with_account():
    cid = new_customer("9000000008")
    bank.open_account(cid, 1, "SALARY", 0, admin)
    with pytest.raises(bank.BankError):
        bank.delete_customer(cid, admin)


def test_reports():
    for name in bank.REPORTS:
        bank.run_report(name)
    assert bank.dashboard_numbers()["customers"] >= 300
