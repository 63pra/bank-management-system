# Bank Management System

A bank management project made with Python and MySQL. Bank staff can log in, add customers,
open accounts and do deposits, withdrawals and transfers. It also has a dashboard and reports.
The UI is made with Streamlit.

![Dashboard](docs/screenshots/dashboard.png)

## Tech used

- Python
- MySQL (mysql-connector-python)
- Streamlit and Pandas for the UI
- Faker for sample data
- pytest for testing

## Features

- Staff login with 3 roles: Teller, Manager, Admin
- Add, update and search customers, KYC status (only Manager/Admin can change KYC)
- Open accounts (Savings, Current, Salary) - only for KYC verified customers
- Freeze / activate / close accounts
- Deposit, withdraw and transfer money
- Minimum balance and daily withdrawal limit for each account type
- Transaction history with filters (account, type, date, reference no)
- Dashboard with total balance, today's transactions, charts
- 10 reports (monthly trend, top customers, branch wise balance, most active accounts, audit log etc.)
- Audit log of every action done by staff

| Account type | Min balance | Daily withdrawal limit |
|---|---|---|
| Savings | 1,000 | 50,000 |
| Current | 5,000 | 2,00,000 |
| Salary | 0 | 1,00,000 |

## How money is kept safe

Deposit, withdraw and transfer run inside a MySQL transaction. The account row is locked
with `SELECT ... FOR UPDATE`, so if two withdrawals happen at the same time the balance
can't go wrong. If anything fails, the transaction is rolled back. For transfers both
accounts are locked in the same order (sorted by account number) to avoid a deadlock.
Deposit, withdraw and transfer all use the same `run_transaction()` function.

## Files

```
app.py      - Streamlit UI (all pages)
bank.py     - all the bank logic (customers, accounts, transactions, reports)
db.py       - MySQL connection and table creation
seed.py     - adds sample data
tests/      - pytest tests
```

## Tables

`branches`, `account_types`, `employees`, `customers`, `accounts`, `transactions`, `audit_log`

## How to run

1. Install Python and MySQL.
2. Install the packages:

```
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and put your MySQL username and password.
4. Create the database, tables and sample data (this deletes old data):

```
python seed.py
```

5. Run the app:

```
streamlit run app.py
```

Login with `admin@bmsbank.com` / `Password@123`
(also `manager@bmsbank.com` and `teller@bmsbank.com` with the same password).

## Run tests

```
python seed.py
pytest
```

## What I learned

- Using transactions, commit and rollback in MySQL from Python
- Row locking with `FOR UPDATE`
- Writing JOIN and GROUP BY queries for reports
- Making a UI with Streamlit
