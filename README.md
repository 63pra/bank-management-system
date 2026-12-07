# Bank Management System

A bank management project I built to practice MySQL and Flask. Bank staff can log in,
add customers, open accounts and do deposits, withdrawals and transfers. There is
also a dashboard and a reports page with some charts.

I tried to put most of the rules inside MySQL itself (constraints, stored procedures
and triggers) so that the balance can't go wrong even if someone runs SQL directly.

![Dashboard](docs/screenshots/02_dashboard.png)

## Tech used

- Python, Flask
- MySQL 8 (no ORM, plain SQL queries)
- HTML, Bootstrap, JavaScript, Chart.js
- bcrypt for passwords, Faker for dummy data
- pytest for tests

## Features

- Login for staff with 3 roles: Teller, Manager, Admin
- Add / edit / search customers, KYC status
- Open and close accounts (Savings, Current, Salary)
- Deposit, withdraw and transfer money (done with stored procedures and transactions)
- Minimum balance and daily withdrawal limit checks
- Transaction history with filters
- Dashboard and reports (monthly trend, top customers, branch wise data etc.)

## Database

Main tables: `branches`, `account_types`, `customers`, `employees`, `accounts`,
`transactions`, `transfers`, `beneficiaries`, `audit_logs`.

![ER Diagram](docs/er_diagram_core.svg)

SQL files are in the `database/` folder:

- `01_schema.sql` - tables and constraints
- `02_indexes.sql` - indexes
- `03_views.sql` - views used in reports
- `04_procedures.sql` - deposit, withdraw, transfer procedures
- `05_triggers.sql` - triggers for audit log
- `analytical_queries.sql` - some analysis queries I wrote

## How to run

1. Install Python 3.10+ and MySQL 8, and make sure `mysql` works in the terminal.
2. Clone the repo and install packages:

```
git clone https://github.com/63pra/bank-management-system.git
cd bank-management-system
python -m venv venv
venv\Scripts\activate        (on Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and put your MySQL username and password.
4. Create the database with sample data:

```
python scripts/generate_seed.py
python scripts/setup_db.py --with-seed
```

5. Start the app:

```
python run.py
```

Open http://127.0.0.1:5000 and login with `admin@bmsbank.example.com` / `Password@123`
(this is only the demo user from the seed data).

## Run tests

```
python scripts/setup_db.py --test
pytest
```

## Project structure

```
app/
  routes/      api and page routes
  services/    logic for customers, accounts, transactions, reports
  database/    mysql connection
  templates/   html pages
database/      sql files
scripts/       setup and seed data scripts
static/        css, js
tests/
```

## Screenshots

| Customers | Transactions | Reports |
|---|---|---|
| ![](docs/screenshots/03_customers.png) | ![](docs/screenshots/05_transactions.png) | ![](docs/screenshots/06_reports.png) |

## What I learned

- How transactions and `SELECT ... FOR UPDATE` stop two transfers from messing up a balance
- Writing stored procedures and triggers in MySQL
- Using indexes and checking queries with `EXPLAIN`
- Connecting Flask with MySQL without an ORM
