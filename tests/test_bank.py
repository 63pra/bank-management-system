# run "python seed.py" before "pytest"
import sys
from datetime import date

import pytest

sys.path.insert(0, ".")
import bank

admin = bank.login("admin@bmsbank.com", "Password@123")
teller = bank.login("teller@bmsbank.com", "Password@123")


def new_account(phone, acc_type, deposit, kyc="VERIFIED"):
    cid = bank.add_customer({"first_name": "Test", "last_name": "User", "dob": date(1999, 5, 1),
                             "email": f"t{phone}@mail.com", "phone": phone, "city": "Pune"}, admin)
    bank.set_customer_status(cid, "kyc_status", kyc, admin)
    return bank.open_account(cid, 1, acc_type, deposit, admin)


def test_kyc_and_roles():
    with pytest.raises(bank.BankError):
        new_account("9000000001", "SAVINGS", 5000, kyc="PENDING")
    with pytest.raises(bank.BankError):
        bank.set_customer_status(1, "kyc_status", "VERIFIED", teller)


def test_minimum_balance():
    acc = new_account("9000000002", "SAVINGS", 5000)
    assert bank.move_money(teller, 2000, from_acc=acc)[1] == 3000
    with pytest.raises(bank.BankError):
        bank.move_money(teller, 2500, from_acc=acc)  # would go below 1000


def test_daily_limit():
    acc = new_account("9000000003", "SAVINGS", 100000)
    bank.move_money(teller, 40000, from_acc=acc)
    with pytest.raises(bank.BankError):
        bank.move_money(teller, 20000, from_acc=acc)  # 60000 is more than 50000 limit


def test_transfer():
    a = new_account("9000000004", "SAVINGS", 10000)
    b = new_account("9000000005", "CURRENT", 5000)
    bank.move_money(teller, 3000, from_acc=a, to_acc=b)
    assert bank.get_account(a)["balance"] == 7000
    assert bank.get_account(b)["balance"] == 8000


def test_close_account():
    acc = new_account("9000000006", "SALARY", 500)
    with pytest.raises(bank.BankError):
        bank.change_account_status(acc, "CLOSED", admin)  # balance is not zero
    bank.move_money(teller, 500, from_acc=acc)
    bank.change_account_status(acc, "CLOSED", admin)
    with pytest.raises(bank.BankError):
        bank.move_money(teller, 100, to_acc=acc)
