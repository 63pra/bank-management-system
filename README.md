# Bank Management System

A retail-banking back office built database-first: **MySQL 8** for the rules,
**raw SQL** throughout, and two interchangeable front ends over one unchanged
service layer — a **Flask** REST API + Jinja UI, and a **Streamlit** app
(`streamlit run streamlit_app.py`, see [STREAMLIT.md](STREAMLIT.md)).

Deposits, withdrawals and transfers are ACID-safe at the database, the ledger is
append-only and enforced by triggers, and every performance claim in the docs is
a measurement rather than an estimate.

![Dashboard](docs/screenshots/02_dashboard.png)

---

## Why it is built this way

Every rule that protects money is enforced in **MySQL itself**, not only in
Python. If someone bypasses the API and runs raw SQL in Workbench, the database
still refuses to corrupt itself.

```
Python gives the readable error.      MySQL gives the guarantee.
──────────────────────────────        ───────────────────────────
"Amount must be > 0"          400  →  CHECK (amount > 0)
"Insufficient funds"          409  →  CHECK (balance >= 0)
"Accounts must differ"        400  →  CHECK (from_account_id <> to_account_id)
"Account not found"           404  →  FOREIGN KEY ... ON DELETE RESTRICT
transfers are all-or-nothing       →  one InnoDB transaction + SELECT ... FOR UPDATE
```

There is **no ORM**, on purpose. An ORM would hide the thing this project exists
to demonstrate.

---

## Verified results

Everything below is reproduced by a script in this repository.

| | Result | How to reproduce |
|---|---|---|
| Schema self-check | **38/38 pass** | `python scripts/verify_schema.py` |
| Test suite | **143 pass** (incl. 4 concurrency tests) | `pytest` |
| End-to-end API check | **67/67 endpoints** | `python scripts/smoke_test.py` |
| Ledger reconciliation | **0 discrepancies** across 56,390 transactions | `SELECT * FROM vw_account_balance_check WHERE discrepancy <> 0` |
| Index optimisation | **median +25.8%** (range 25.8–30.0% over 3 runs) | `python scripts/benchmark.py` |
| Best single index | **+88.4%** (`idx_txn_type_date`) | `benchmarks/results.json` |
| Best single query rewrite | **+77.3%** (sargable date range) | `docs/performance_analysis.md` |

---

## Features

**Banking operations**
- Deposit, withdraw, transfer — each a stored procedure owning its own transaction
- Minimum-balance and daily-withdrawal-limit rules driven by the product catalogue
- Append-only ledger; a reversal is a compensating entry, never an edit
- Transfers write one parent row plus exactly two ledger legs

**Customers and accounts**
- Full CRUD, prefix search, pagination, KYC workflow
- Three products (Savings / Current / Salary) with per-product rules
- Account lifecycle: open → active → frozen/dormant → closed
- Soft close, never a hard delete, wherever money history exists

**Analytics**
- 12 business questions in SQL — CTEs, window functions, `ROLLUP`, statistical thresholding
- Dashboard and reports pages backed by those same queries

**Security**
- bcrypt (cost 12) employee passwords, three roles with per-endpoint authorization
- 100% parameterised SQL; the one unavoidable dynamic identifier goes through an allow-list
- Credentials in `.env`, least-privilege MySQL grants, no stack traces in responses

---

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Database | MySQL 8.0 (InnoDB) | `CHECK` constraints are real in 8.0 (silently ignored in 5.7); window functions and CTEs |
| Driver | `mysql-connector-python` | Official; pure Python, so it installs on Windows with no compiler |
| Backend | Python 3.10+ / Flask 3 | Small enough that the SQL stays the visible part |
| ORM | **none** | Raw, parameterised SQL |
| Auth | Flask session + bcrypt | TELLER / MANAGER / ADMIN |
| Frontend | Jinja2 + Bootstrap 5 + vanilla JS + Chart.js | No build step; assets vendored, so it runs offline |
| Seed data | Faker (`en_IN`), fixed seed 42 | Realistic and byte-for-byte reproducible |
| Tests | pytest against real MySQL | Mocks would accept a negative balance |

---

## Architecture

```
Browser (Bootstrap + fetch)
        │  JSON
┌───────▼─────────────────────────────────────────────┐
│ Routes      app/routes/    HTTP only — no SQL       │
│ Services    app/services/  business logic, unit of work │
│ Data access app/database/  pool, transaction(), helpers │
│                            ← the ONLY module that opens a cursor
└───────┬─────────────────────────────────────────────┘
        │
   MySQL 8 / InnoDB
   10 tables · 13 FKs · 24 CHECKs · 42 indexes · 5 views · 6 procedures · 5 triggers
```

Full detail in [`docs/architecture.md`](docs/architecture.md).

---

## Database schema

Ten tables. Full column-by-column spec in
[`docs/database_design.md`](docs/database_design.md).

| Table | Purpose |
|---|---|
| `branches` | Physical branches with real-format IFSC codes |
| `account_types` | Product catalogue — minimum balance, interest, daily limit |
| `customers` | Account holders, KYC state |
| `employees` | Staff logins, bcrypt hashes, roles |
| `accounts` | A customer's account at a branch |
| `transfers` | Parent record tying the two legs of a transfer together |
| `transactions` | The ledger — append-only |
| `beneficiaries` | Saved payees |
| `audit_logs` | Trigger-written trail; deliberately has no foreign keys |
| `ref_sequences` | Reference-number counters (MySQL has no `SEQUENCE`) |

### ER diagram

```mermaid
erDiagram
    CUSTOMERS ||--o{ ACCOUNTS : owns
    BRANCHES  ||--o{ ACCOUNTS : homes
    BRANCHES  ||--o{ EMPLOYEES : employs
    ACCOUNT_TYPES ||--o{ ACCOUNTS : classifies
    ACCOUNTS  ||--o{ TRANSACTIONS : records
    TRANSFERS ||--|{ TRANSACTIONS : "produces 2 legs"
    ACCOUNTS  ||--o{ TRANSFERS : "from / to"
    CUSTOMERS ||--o{ BENEFICIARIES : saves
    EMPLOYEES |o--o{ TRANSACTIONS : performs
```

The full diagram with every column is in [`docs/er_diagram.md`](docs/er_diagram.md).

**Three design decisions worth defending:**

1. **`transfers` is its own table.** A transfer writes one parent row plus two
   ledger legs. That keeps "account 41's history" a single indexed
   `WHERE account_id = 41` instead of `WHERE from_id = 41 OR to_id = 41`, and
   gives status and reversal something to attach to.
2. **`transactions.balance_after` is a knowing denormalisation.** Strictly it
   breaks 3NF. It is kept because statements would otherwise need a window
   function over all prior rows, and the table is append-only so the value cannot
   go stale.
3. **`ON DELETE RESTRICT` on everything money-bearing.** No cascade ever touches
   the ledger. "Delete customer" soft-closes; a real `DELETE` returns 409 if
   accounts exist — and that is a test case, not a Python `if`.

---

## Installation — Windows

**1. MySQL 8**

Install via the [MySQL Installer](https://dev.mysql.com/downloads/installer/)
(Server + Workbench). Add the `bin` folder to `PATH` so `mysql` works in a
terminal:

```bat
setx PATH "%PATH%;C:\Program Files\MySQL\MySQL Server 8.0\bin"
mysql --version
```

**2. The project**

```bat
git clone https://github.com/63pra/bank-management-system.git
cd bank-management-system

py -3.11 -m venv venv
venv\Scripts\activate

pip install -r requirements.txt
```

**3. A least-privilege database user**

Do not run the app as `root`. In MySQL Workbench or `mysql -u root -p`:

```sql
CREATE USER 'bank_app'@'localhost' IDENTIFIED BY 'choose-a-strong-password';
GRANT SELECT, INSERT, UPDATE, EXECUTE, SHOW VIEW ON bank_db.*   TO 'bank_app'@'localhost';
GRANT DELETE ON bank_db.customers      TO 'bank_app'@'localhost';
GRANT DELETE ON bank_db.beneficiaries  TO 'bank_app'@'localhost';
GRANT ALL PRIVILEGES ON bank_db_test.* TO 'bank_app'@'localhost';
FLUSH PRIVILEGES;
```

Note what is **not** granted: no `DELETE` on `accounts` or `transactions`, no
`DROP`, no `GRANT`. The application cannot destroy financial history even if it
is compromised.

Schema creation needs more rights than the app user has, so run the setup script
as `root` once (`--user root` in `.env`, or run `scripts/setup_db.py` with root
credentials and then switch `.env` back to `bank_app`).

**4. Configuration**

```bat
copy .env.example .env
notepad .env
```

Set `DB_PASSWORD`, and generate a real secret key:

```bat
python -c "import secrets; print(secrets.token_hex(32))"
```

**5. Build the database and load data**

```bat
python scripts\generate_seed.py
python scripts\setup_db.py --with-seed
```

That creates 600 customers, 843 accounts and ~56,000 transactions. The seed is
generated from a fixed random seed, so it is identical on every machine.

**6. Run**

```bat
python run.py
```

Open <http://127.0.0.1:5000>. Sign in with:

| Email | Password | Role |
|---|---|---|
| `admin@bmsbank.example.com` | `Password@123` | ADMIN |
| `emp0001@bmsbank.example.com` | `Password@123` | MANAGER |
| `emp0002@bmsbank.example.com` | `Password@123` | TELLER |

*(Demo credentials for seeded data only. All employees share a password because
the seed uses deterministic salts for reproducibility — real accounts created
through `auth_service.create_employee` get a random salt.)*

**macOS / Linux** — identical, with `python3 -m venv venv && source venv/bin/activate`
and `cp` instead of `copy`.

**Streamlit front end** — instead of `python run.py`, run
`streamlit run streamlit_app.py` and open <http://localhost:8501>. The sign-in
page has one-click buttons for the three demo accounts.

### Troubleshooting on Windows

| Symptom | Cause | Fix |
|---|---|---|
| `pip` / `python` is not recognized | Python was installed without "Add to PATH", or only the `py` launcher is available | Use `py -3.10 -m venv venv`, then `.\venv\Scripts\Activate.ps1`; inside the venv `python` and `pip` work |
| `Activate.ps1 cannot be loaded because running scripts is disabled` | PowerShell execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, once |
| `py -3.12` says *No suitable Python runtime found* | That version is not installed (`py -0` lists what is) | Use any installed 3.10+ version, or install the one you want from python.org |
| `setup_db.py` fails with `FileNotFoundError: [WinError 2]` | The `mysql` client is not on `PATH` | `$env:Path += ";C:\Program Files\MySQL\MySQL Server 8.0\bin"` (current window), or add it permanently in *Environment Variables* |
| `UnicodeEncodeError: 'charmap' codec can't encode character` | Older versions of `setup_db.py` piped SQL in the Windows code page | Fixed: the script now sends SQL to `mysql` as UTF-8 |
| `Access denied for user` | Wrong `DB_USER` / `DB_PASSWORD` in `.env`, or `bank_app` was never created | Check `.env`; build the schema as `root` first (see step 3) |
| `Can't connect to MySQL server on '127.0.0.1'` | The MySQL service is stopped | `Win+R` → `services.msc` → start **MySQL80** |
| Sign-in says *Email and password are required* | The grey text in the email box is only a placeholder | Type the email, or use a demo-account button |

---

## Environment variables

| Key | Purpose |
|---|---|
| `DB_HOST` `DB_PORT` `DB_USER` `DB_PASSWORD` `DB_NAME` | MySQL connection |
| `DB_TEST_NAME` | Database the test suite builds and rebuilds |
| `DB_POOL_SIZE` | Pooled connections — must exceed the parallel fetches on one page |
| `SECRET_KEY` | Flask session signing |
| `BCRYPT_ROUNDS` | Password hashing cost (12) |
| `SEED_RANDOM_SEED` `SEED_CUSTOMERS` `SEED_TRANSACTIONS` | Seed generation |

`.env` is git-ignored. `.env.example` is committed with placeholders only.

---

## API

All endpoints require a session except `POST /api/auth/login`.

| Method | Endpoint | Notes |
|---|---|---|
| `POST` | `/api/auth/login` · `/logout` · `GET /me` | |
| `GET` | `/api/customers` | `?search=&status=&kyc_status=&sort_by=&page=&limit=` |
| `GET` | `/api/customers/<id>` · `/summary` · `/accounts` | |
| `POST` | `/api/customers` | 201 |
| `PUT` | `/api/customers/<id>` | |
| `PATCH` | `/api/customers/<id>/kyc` | **MANAGER / ADMIN** |
| `PATCH` | `/api/customers/<id>/deactivate` | **MANAGER / ADMIN** |
| `DELETE` | `/api/customers/<id>` | **ADMIN**; 409 if accounts exist |
| `GET` | `/api/accounts` | `?search=&status=&account_type=&branch_id=` |
| `GET` | `/api/accounts/<id>` · `/balance` · `/transactions` | |
| `POST` | `/api/accounts` | 201; requires verified KYC |
| `PUT` | `/api/accounts/<id>` | status change · **MANAGER / ADMIN** |
| `PATCH` | `/api/accounts/<id>/close` | **MANAGER / ADMIN**; 409 if balance ≠ 0 |
| `POST` | `/api/transactions/deposit` · `/withdraw` · `/transfer` | 201 |
| `GET` | `/api/transactions/recent` · `/<reference_no>` | |
| `GET` | `/api/reports/...` | 11 analytical endpoints |

**Status codes:** 200 · 201 · 400 validation · 401 unauthenticated · 403 forbidden ·
404 not found · 409 business-rule violation · 500 unexpected.

```jsonc
// success
{ "success": true, "data": { ... }, "meta": { "page": 1, "total": 600 } }
// failure
{ "error": "BUSINESS_RULE_VIOLATION", "message": "Insufficient funds.", "field": "amount" }
```

Transaction-history filtering:

```
GET /api/accounts/41/transactions?type=WITHDRAWAL&from=2026-01-01&to=2026-06-30
                                 &sort_by=amount&direction=desc&page=2&limit=25
```

---

## Sample SQL

**A transfer, atomically** (`database/04_procedures.sql`):

```sql
START TRANSACTION;
  -- both rows locked in ascending account_id order: A→B and B→A cannot deadlock
  SELECT balance INTO v_from FROM accounts WHERE account_id = lower_id  FOR UPDATE;
  SELECT balance INTO v_to   FROM accounts WHERE account_id = higher_id FOR UPDATE;
  INSERT INTO transfers ... status = 'PENDING';
  UPDATE accounts SET balance = balance - amt WHERE account_id = from_id;
  UPDATE accounts SET balance = balance + amt WHERE account_id = to_id;
  INSERT INTO transactions ... 'TRANSFER_OUT' ...;
  INSERT INTO transactions ... 'TRANSFER_IN'  ...;
  UPDATE transfers SET status = 'COMPLETED';
COMMIT;
-- DECLARE EXIT HANDLER FOR SQLEXCEPTION → ROLLBACK; RESIGNAL
```

**Top customers, ranked** (`database/analytical_queries.sql` Q2):

```sql
WITH customer_volume AS (
    SELECT c.customer_id,
           CONCAT_WS(' ', c.first_name, c.last_name) AS customer_name,
           COUNT(t.transaction_id) AS txn_count,
           SUM(t.amount)           AS total_value
    FROM customers c
    JOIN accounts     a ON a.customer_id = c.customer_id
    JOIN transactions t ON t.account_id  = a.account_id
    WHERE t.status = 'SUCCESS'
    GROUP BY c.customer_id, c.first_name, c.last_name
)
SELECT RANK() OVER (ORDER BY total_value DESC) AS rank_position,
       customer_name, txn_count, total_value,
       ROUND(100.0 * total_value / SUM(total_value) OVER (), 2) AS pct_of_total
FROM customer_volume
ORDER BY total_value DESC
LIMIT 10;
```

**The integrity proof** — must return zero rows:

```sql
SELECT * FROM vw_account_balance_check WHERE discrepancy <> 0;
```

All twelve queries, with results and business interpretation, are in
[`docs/analytics_report.md`](docs/analytics_report.md).

---

## Performance optimisation

Full method and results: [`docs/performance_analysis.md`](docs/performance_analysis.md).

**Median +25.8% across eight queries**, measured with warm caches, 51 samples
each, and the whole suite repeated three times.

| Change | Measured |
|---|---|
| `idx_txn_type_date` — deposit/withdrawal split | **+88.4%** (`ALL` 56,390 rows → `range` 1,699) |
| `YEAR(txn_date)=2026` → `txn_date >= '2026-01-01' AND < '2027-01-01'` | **+77.3%** |
| `SELECT *` from a 4-table view → narrow select | **+44.5%** |
| `idx_cust_name` — surname prefix search | **+39.3%** |
| `idx_txn_date` — monthly aggregation | **+28.5%** |
| `idx_txn_account_date` — statement | +15% timing; **filesort eliminated** |
| Composite indexes on `accounts` (843 rows) | **~0% — no measurable effect** |
| `NOT IN` → `NOT EXISTS` | **−2.7% — identical plans**; a correctness fix, not a speed one |
| `OR` → `UNION ALL` | **−21.8% — the rewrite is worse**; index merge already handled it |

The negative results are kept deliberately. A benchmark that only reports wins
is not a benchmark.

---

## Testing

```bash
pytest                      # 143 tests
pytest --cov=app            # with coverage
python scripts/verify_schema.py   # 38 database-level checks
python scripts/smoke_test.py      # 67 end-to-end API checks
```

Tests run against a **real MySQL database** (`bank_db_test`), rebuilt from the
same SQL files as production. Mocks were rejected: a mocked connection would
happily accept a negative balance, so a suite built on them would pass while
proving nothing.

| File | Covers |
|---|---|
| `test_transactions.py` | Deposits, withdrawals, transfers; rollback; decimal precision; daily limits |
| `test_constraints.py` | CHECK constraints, FK RESTRICT/CASCADE, ledger immutability, audit triggers, reconciliation |
| `test_customers_accounts.py` | CRUD, validation, KYC gating, account lifecycle |
| `test_security.py` | 8 injection payloads × 4 entry points, bcrypt, role enforcement, error-leak checks |
| `test_concurrency.py` | Lost-update, deadlock, money conservation under load |

**The concurrency tests were verified to have teeth.** Removing the
ascending-`account_id` lock ordering from `sp_transfer_funds` and re-running
`test_opposing_transfers_do_not_deadlock` produces
`MySQL error 1213: Deadlock found when trying to get lock`. With the ordering in
place, the same load completes cleanly. A test that cannot fail proves nothing.

---

## Screenshots

**Streamlit sign-in**

![Streamlit sign-in](docs/screenshots/streamlit/00_login.png)

**Flask front end**

| | |
|---|---|
| ![Customers](docs/screenshots/03_customers.png) | ![Accounts](docs/screenshots/04_accounts.png) |
| ![Transactions](docs/screenshots/05_transactions.png) | ![Reports](docs/screenshots/06_reports.png) |
| ![Account detail](docs/screenshots/07_account_detail.png) | ![Login](docs/screenshots/01_login.png) |

---

## Project structure

```
bank-management-system/
├── app/
│   ├── database/db.py        # the only module that opens a cursor
│   ├── services/             # business logic + unit of work
│   ├── routes/               # HTTP only, no SQL
│   ├── utils/                # validators, errors, decorators
│   └── templates/
├── static/{css,js,vendor}/
├── database/
│   ├── 01_schema.sql   02_indexes.sql   03_views.sql
│   ├── 04_procedures.sql   05_triggers.sql   06_seed.sql (generated)
│   └── analytical_queries.sql
├── scripts/
│   ├── setup_db.py  generate_seed.py  verify_schema.py
│   ├── benchmark.py  run_analytics.py  smoke_test.py
├── tests/
├── docs/
│   ├── architecture.md  database_design.md  er_diagram.md
│   ├── performance_analysis.md  analytics_report.md
│   ├── interview_questions.md  resume_alignment.md
│   └── screenshots/
├── .env.example  .gitignore  requirements.txt  run.py  README.md
```

SQL files are numbered because order matters — views reference tables,
procedures reference views, the seed needs everything.

---

## Known limitations

Stated plainly, because a portfolio project that claims to be production-ready
is not credible:

- **Single-node.** No replication, no read replicas, no failover.
- **`ref_sequences` serialises every money operation on one row.** Fine at this
  scale; a real bank would shard the counter per branch or per day.
- **Sessions are server-side cookies.** No refresh tokens, no MFA, no rate
  limiting on login.
- **No interest accrual, statements, cheque clearing, standing instructions, or
  regulatory reporting.**
- **Synthetic data is smoother than reality** — transaction amounts are uniform
  where real ones are log-normal, and no account is ever closed with an outflow.
  Both are noted where they affect a conclusion in `docs/analytics_report.md`.
- **Amounts are stored without a currency column.** Single-currency by design.

---

## Future improvements

- Interest accrual as a scheduled job, posting to the ledger like any other credit
- Monthly statement generation (PDF) from `vw_transaction_summary`
- Table partitioning on `transactions` by month once row count justifies it
- Read replica for the analytics endpoints so reporting cannot slow the ledger
- Redis-backed sessions and login rate limiting
- Docker Compose for one-command setup
- A proper cohort analysis of the activity decline found in `analytics_report.md` Q3

---

## Documentation

| Document | Contents |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | Layers, request lifecycle, concurrency, security posture |
| [`docs/database_design.md`](docs/database_design.md) | Every table, constraint, index; normalisation proof |
| [`docs/er_diagram.md`](docs/er_diagram.md) | Full and simplified ER diagrams |
| [`docs/performance_analysis.md`](docs/performance_analysis.md) | Benchmark method, EXPLAIN plans, results including negatives |
| [`docs/analytics_report.md`](docs/analytics_report.md) | 12 business questions with results and interpretation |
| [`docs/interview_questions.md`](docs/interview_questions.md) | 35 Q&A plus a 2-minute project pitch |
| [`docs/resume_alignment.md`](docs/resume_alignment.md) | Honest audit of what the code does and does not support |

---

## Author

**Pranav** — final-year Information Science and Engineering.

Built as a portfolio project for Data Analyst / Business Analyst roles. The
emphasis throughout is on database design, SQL depth, and measurement rather
than UI surface area.
