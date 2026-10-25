# Quickstart

## The short version

**Windows** — double-click, in this order:

1. `setup.bat` — once, after cloning
2. `run.bat` — every time you want to use it
3. Open <http://127.0.0.1:5000>, sign in as
   `admin@bmsbank.example.com` / `Password@123`

**macOS / Linux**

```bash
./setup.sh
./run.sh
```

That's it. Everything below is only if you want to know what those scripts do,
or something went wrong.

---

## Before you start

You need two things installed:

| | Check it works | If it doesn't |
|---|---|---|
| **Python 3.10+** | `python --version` | Install from python.org, tick **"Add python.exe to PATH"** |
| **MySQL 8** | `mysql --version` | Install via the MySQL Installer (Server + Workbench), then add `C:\Program Files\MySQL\MySQL Server 8.0\bin` to PATH and open a **new** terminal |

You also need your **MySQL root password** — the one you chose during the MySQL
installation. `setup.bat` will ask you to put it in `.env`.

---

## What setup.bat actually does

Nothing magic — these seven steps, which you can run by hand if you prefer:

```bat
python -m venv venv                        :: 1. isolated environment
venv\Scripts\activate                      :: 2. use it
pip install -r requirements.txt            :: 3. Flask, MySQL driver, bcrypt, Faker, pytest
copy .env.example .env                     :: 4. config file
notepad .env                               :: 5. set DB_USER=root and DB_PASSWORD=...
python scripts\generate_seed.py            :: 6. build 67,691 rows of fake data (~20s)
python scripts\setup_db.py --with-seed     :: 7. create the schema and load it (~5s)
```

Then start it:

```bat
python run.py
```

---

## Checking it works

`verify.bat` runs everything. Or individually:

```bat
python scripts\verify_schema.py    :: 38 database-level checks
python -m pytest                   :: 143 tests
python scripts\smoke_test.py       :: 67 API endpoint checks
python scripts\run_analytics.py    :: the 12 business questions
python scripts\benchmark.py        :: the 25.8% figure (takes ~2 minutes)
```

> **Careful:** `verify_schema.py` **drops and rebuilds** the database and does
> not reload the seed. Run `python scripts\setup_db.py --with-seed` afterwards
> to get your demo data back. `verify.bat` does this for you.

---

## Demo logins

| Email | Password | Role | Can do |
|---|---|---|---|
| `admin@bmsbank.example.com` | `Password@123` | ADMIN | everything, including deleting customers |
| `emp0001@bmsbank.example.com` | `Password@123` | MANAGER | KYC changes, closing accounts |
| `emp0002@bmsbank.example.com` | `Password@123` | TELLER | deposits, withdrawals, transfers |

Sign in as the teller to see role-based authorization refuse things.

---

## A five-minute demo tour

Useful if you are showing this to someone.

1. **Dashboard** — 602 customers, 56,000+ transactions, live charts.
2. **Transactions page** — deposit into an account, watch the balance update.
   Then try to withdraw more than the balance: it is refused with a clear
   message, and the ledger is untouched.
3. **Accounts → open one** — filter the history by type and date range.
4. **Reports** — every panel is one SQL query; the outlier panel scores accounts
   against the population mean and standard deviation.
5. **Sign out, sign in as the teller** — try to change a customer's KYC. 403.
6. **The clincher** — in MySQL Workbench:
   ```sql
   SELECT * FROM vw_account_balance_check WHERE discrepancy <> 0;
   ```
   Zero rows: every stored balance matches its ledger history across 56,390
   transactions. Then try to break it:
   ```sql
   UPDATE accounts SET balance = 999999 WHERE account_id = 1;   -- audited
   DELETE FROM transactions WHERE transaction_id = 1;           -- refused by trigger
   UPDATE accounts SET balance = -1 WHERE account_id = 1;       -- refused by CHECK
   ```

---

## If something goes wrong

**`'mysql' is not recognized`** — MySQL's `bin` folder is not on PATH. Add
`C:\Program Files\MySQL\MySQL Server 8.0\bin` and open a **new** terminal;
`setx` does not affect the window you typed it in.

**`Access denied for user`** — wrong `DB_PASSWORD` in `.env`. Confirm it with
`mysql -u root -p` first.

**`Can't connect to MySQL server`** — the service is not running. Press
`Win+R`, type `services.msc`, find **MySQL80**, click Start.

**`ERROR 1419 ... SUPER privilege ... binary logging`** — you are running as a
non-root user. Either use root for setup, or run once as root:
`SET GLOBAL log_bin_trust_function_creators = 1;`

**`ERROR 1062: Duplicate entry '1' for key 'accounts.PRIMARY'`** — you loaded
`06_seed.sql` into a database that already has data. The seed inserts explicit
primary keys, so it needs an empty schema. Use
`python scripts\setup_db.py --with-seed`, which recreates first.

**`database/06_seed.sql is missing`** — it is generated, not committed (9 MB).
Run `python scripts\generate_seed.py`.

**`ModuleNotFoundError: No module named 'app'`** — run commands from the project
root, not from inside `scripts\`.

**`Unknown database 'bank_db_test'`** (tests only) —
```sql
CREATE DATABASE bank_db_test;
```

**Port 5000 already in use** — change `APP_PORT` in `.env`.

**Intermittent 500s on the reports page** — raise `DB_POOL_SIZE` in `.env`.
That page issues eight parallel requests.
