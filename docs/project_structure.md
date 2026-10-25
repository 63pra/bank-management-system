# Project Structure

```
bank-management-system/
│
├── app/
│   ├── __init__.py                 # create_app() factory, blueprint + error-handler registration
│   ├── config.py                   # reads .env into a Config class (dev / test configs)
│   │
│   ├── database/
│   │   ├── __init__.py
│   │   ├── connection.py           # MySQLConnectionPool + get_conn()
│   │   └── db.py                   # transaction() context manager, query()/execute() helpers,
│   │                               #   call_proc() — the only place cursors are created
│   │
│   ├── models/                     # plain dataclasses + row->dict mappers (NOT an ORM)
│   │   ├── __init__.py
│   │   ├── customer.py
│   │   ├── account.py
│   │   ├── transaction.py
│   │   └── employee.py
│   │
│   ├── services/                   # business logic + unit of work
│   │   ├── __init__.py
│   │   ├── customer_service.py
│   │   ├── account_service.py
│   │   ├── transaction_service.py  # deposit / withdraw / transfer — ACID boundaries live here
│   │   ├── report_service.py       # runs the analytical SQL for the dashboard + reports page
│   │   └── auth_service.py         # bcrypt verify, session handling
│   │
│   ├── routes/                     # Flask Blueprints — HTTP only, no SQL
│   │   ├── __init__.py
│   │   ├── auth.py                 # /api/auth/login, /logout
│   │   ├── customers.py            # /api/customers...
│   │   ├── accounts.py             # /api/accounts...
│   │   ├── transactions.py         # /api/transactions/deposit|withdraw|transfer
│   │   ├── reports.py              # /api/reports/...
│   │   └── web.py                  # server-rendered page routes
│   │
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── validators.py           # amount, email, phone, pincode, date-range checks
│   │   ├── errors.py               # ValidationError / NotFoundError / BusinessRuleError
│   │   ├── decorators.py           # @login_required, @role_required('MANAGER','ADMIN')
│   │   └── responses.py            # ok() / fail() JSON envelopes + status codes
│   │
│   └── templates/
│       ├── base.html               # Bootstrap 5 shell, navbar, flash area
│       ├── login.html
│       ├── dashboard.html
│       ├── customers.html
│       ├── customer_detail.html
│       ├── accounts.html
│       ├── account_detail.html     # balance + paginated transaction history
│       ├── transactions.html       # deposit / withdraw / transfer forms
│       └── reports.html            # analytics + Chart.js
│
├── static/
│   ├── css/style.css
│   └── js/
│       ├── api.js                  # fetch wrapper, error toasts
│       ├── customers.js
│       ├── accounts.js
│       ├── transactions.js
│       └── reports.js
│
├── database/
│   ├── 01_schema.sql               # CREATE DATABASE, 9 tables, all constraints
│   ├── 02_indexes.sql              # the deliberate secondary indexes (§6.3 of database_design.md)
│   ├── 03_views.sql                # 4 views
│   ├── 04_procedures.sql           # sp_deposit, sp_withdraw, sp_transfer_funds, ...
│   ├── 05_triggers.sql             # audit + append-only-ledger enforcement
│   ├── 06_seed.sql                 # generated, reproducible; 500+ records
│   ├── analytical_queries.sql      # the 12 business queries, commented
│   └── benchmark_queries.sql       # the queries measured in Phase 8
│
│   # numeric prefixes so `setup_db.py` can apply them in a guaranteed order
│
├── scripts/
│   ├── generate_seed.py            # Faker(en_IN), seed=42 -> database/06_seed.sql
│   ├── setup_db.py                 # applies 01..06 in order; --with-seed / --test flags
│   ├── benchmark.py                # timed EXPLAIN ANALYZE runs, before/after index
│   └── run_analytics.py            # executes analytical_queries.sql, prints result tables
│
├── tests/
│   ├── conftest.py                 # spins up bank_db_test, fixtures, teardown
│   ├── test_customers.py
│   ├── test_accounts.py
│   ├── test_deposit.py
│   ├── test_withdrawal.py          # includes insufficient-balance negative cases
│   ├── test_transfer.py            # includes rollback + concurrency
│   ├── test_constraints.py         # referential integrity, CHECK violations, append-only ledger
│   └── test_security.py            # SQL-injection payloads against every input
│
├── docs/
│   ├── architecture.md             ✅ Phase 1
│   ├── database_design.md          ✅ Phase 1
│   ├── er_diagram.md               ✅ Phase 1
│   ├── project_structure.md        ✅ Phase 1  (this file)
│   ├── performance_analysis.md     → Phase 8 (real measured numbers)
│   ├── analytics_report.md         → Phase 7 (business questions + insights)
│   ├── interview_questions.md      → Phase 10 (30+ Q&A + 2-minute pitch)
│   ├── resume_alignment.md         → Phase 10 (honest claim audit)
│   └── screenshots/
│
├── .env.example                    # committed template, no real values
├── .env                            # git-ignored
├── .gitignore
├── requirements.txt
├── run.py                          # entry point: `python run.py`
└── README.md
```

## Notes on a few choices

**Numbered SQL files.** `01_schema.sql` … `06_seed.sql` instead of the brief's flat names, because
the order matters — views reference tables, procedures reference views, seed needs everything. A
reviewer cloning the repo can run them alphabetically and it just works, and `setup_db.py` simply
globs and sorts.

**`models/` holds dataclasses, not an ORM.** They give type hints and one place to define how a DB
row becomes JSON, without hiding any SQL.

**`scripts/` is separate from `app/`.** Seeding and benchmarking are developer tools, not part of the
running web application, and should not be importable from a request handler.

**`db.py` is the only module that creates cursors.** Every other module goes through
`query()`, `execute()`, `call_proc()`, or the `transaction()` context manager — which is what makes
"all SQL is parameterised" a checkable claim rather than a hope.

## Windows setup commands (Command Prompt)

These are the exact commands; they will be repeated in the README once the code exists.

```bat
git clone https://github.com/<you>/bank-management-system.git
cd bank-management-system

py -3.11 -m venv venv
venv\Scripts\activate

pip install -r requirements.txt

copy .env.example .env
notepad .env                        :: set DB_PASSWORD to your MySQL root password

python scripts\setup_db.py --with-seed
python run.py                       :: http://127.0.0.1:5000
```

MySQL 8 on Windows is installed via the MySQL Installer (Server + Workbench); after installation
`mysql --version` must work from the terminal, which usually means adding
`C:\Program Files\MySQL\MySQL Server 8.0\bin` to `PATH`.
