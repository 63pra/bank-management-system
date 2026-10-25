# Architecture — Bank Management System

## 1. Design goal

This is a **database-first** project. The Flask layer exists to prove the database works and to
give the schema a demonstrable surface; it is deliberately thin. Every rule that protects money —
non-negative balances, positive amounts, valid foreign keys, atomic transfers — is enforced in
**MySQL itself**, not only in Python. If someone bypasses the API and runs raw SQL, the database
still refuses to corrupt itself.

That decision is the single most defensible thing to say about this project in an interview.

## 2. Layered architecture

```
┌──────────────────────────────────────────────────────────────┐
│  Presentation      Jinja2 templates + Bootstrap 5 + vanilla JS│
│                    (dashboard, customers, accounts, txns,     │
│                     reports) — consumes the REST API by fetch)│
└───────────────────────────┬──────────────────────────────────┘
                            │ HTTP / JSON
┌───────────────────────────▼──────────────────────────────────┐
│  API layer         app/routes/*.py — Flask Blueprints         │
│                    request parsing, HTTP status codes,        │
│                    auth + role decorators, JSON envelopes.    │
│                    NO SQL and NO business rules here.         │
└───────────────────────────┬──────────────────────────────────┘
┌───────────────────────────▼──────────────────────────────────┐
│  Service layer     app/services/*.py                          │
│                    customer_service, account_service,         │
│                    transaction_service, report_service.       │
│                    Owns the unit of work: opens a DB          │
│                    transaction, calls the stored procedure or │
│                    the SQL, commits or rolls back.            │
└───────────────────────────┬──────────────────────────────────┘
┌───────────────────────────▼──────────────────────────────────┐
│  Data-access layer app/database/ — connection pool, a         │
│                    `transaction()` context manager, and       │
│                    query helpers. Every statement is          │
│                    parameterised (%s placeholders).           │
└───────────────────────────┬──────────────────────────────────┘
┌───────────────────────────▼──────────────────────────────────┐
│  MySQL 8 / InnoDB  tables · CHECK + FK constraints · indexes  │
│                    views · stored procedures · triggers       │
└──────────────────────────────────────────────────────────────┘
```

### Why "no SQL in routes"

Routes are the layer most likely to be copy-pasted and modified. Keeping SQL out of them means an
injection bug cannot be introduced by someone editing a route, and it makes the service layer
unit-testable without a running Flask app.

### Two-tier enforcement of business rules

| Rule | Enforced in Python (service) | Enforced in MySQL |
|---|---|---|
| amount > 0 | yes — returns HTTP 400 with a readable message | `CHECK (amount > 0)` |
| balance never negative | yes — returns HTTP 409 "insufficient funds" | `CHECK (balance >= 0)` |
| account must exist | yes — HTTP 404 | `FOREIGN KEY` |
| source ≠ destination | yes — HTTP 400 | `CHECK (from_account_id <> to_account_id)` |
| transfer is all-or-nothing | `BEGIN … COMMIT/ROLLBACK` | InnoDB atomicity + `SELECT … FOR UPDATE` |

Python gives the *good error message*. MySQL gives the *guarantee*. Both are needed.

## 3. Technology stack

| Concern | Choice | Why this and not something else |
|---|---|---|
| Database | **MySQL 8.0 (InnoDB)** | The project's subject matter. 8.0 is required because it actually enforces `CHECK` constraints (5.7 parses and silently ignores them) and supports window functions and CTEs, which the analytics section depends on. |
| DB driver | **mysql-connector-python** | Official Oracle driver, pure-Python so it installs on Windows with no compiler, and its `cursor.execute(sql, params)` is genuinely server-side parameterised. |
| Connection handling | `mysql.connector.pooling.MySQLConnectionPool` | Reconnect handling and bounded concurrency without an ORM. |
| Backend | **Python 3.10+ / Flask 3** | Small enough that the SQL stays the visible part of the project. |
| ORM | **None — raw SQL** | Deliberate. An ORM would hide exactly the skill this project is meant to demonstrate. |
| Auth | Flask session cookie + **bcrypt** password hashing | Employee login with TELLER / MANAGER / ADMIN roles. |
| Config | **python-dotenv**, `.env` (git-ignored), `.env.example` committed | No credential ever reaches the repository. |
| Validation | Small hand-written validators in `app/utils/validators.py` | Fewer dependencies to explain; explicit and readable. |
| Frontend | **Jinja2 + Bootstrap 5 (CDN) + vanilla JS `fetch`** | No build step. `git clone` → `pip install` → run. |
| Charts | **Chart.js (CDN)** on the reports page | Turns the analytical SQL into something visible in a screenshot. |
| Seed data | **Faker** (`en_IN` locale), fixed random seed | Realistic Indian names/addresses/phones from a maintained public library rather than hand-invented strings. Fixed seed ⇒ reproducible dataset. |
| Testing | **pytest** against a throwaway `bank_db_test` database | Real MySQL, not mocks — otherwise the constraint and rollback tests prove nothing. |
| Benchmarking | `EXPLAIN ANALYZE` + a Python harness doing repeated timed runs | Produces the real optimisation numbers for `performance_analysis.md`. |

Not used, on purpose: React, Node, Spring Boot, MongoDB, SQLAlchemy, Docker-only setup.

## 4. Request lifecycle — a transfer

```
POST /api/transactions/transfer
  { "from_account_id": 41, "to_account_id": 88, "amount": 5000, "description": "rent" }

 1. routes/transactions.py   @login_required  → session has an employee
 2. validators               amount is a positive Decimal, ids are ints, ids differ
 3. transaction_service.transfer_funds()
       SET @app_user = 'EMP0007'              -- for the audit trigger
       CALL sp_transfer_funds(%s,%s,%s,%s,%s, @ref,@fb,@tb)
       -- autocommit ON: the PROCEDURE owns the transaction, not Python
 4. sp_transfer_funds:
       DECLARE EXIT HANDLER FOR SQLEXCEPTION → ROLLBACK; RESIGNAL
       START TRANSACTION
       SELECT … FOR UPDATE  both accounts, locked in ascending account_id order
       validate: both ACTIVE, source balance − amount ≥ type minimum balance
       INSERT transfers            (parent record, status PENDING)
       UPDATE accounts  source  −amount
       UPDATE accounts  dest    +amount
       INSERT transactions  TRANSFER_OUT leg (balance_after = new source balance)
       INSERT transactions  TRANSFER_IN  leg (balance_after = new dest   balance)
       UPDATE transfers    status = COMPLETED
       COMMIT
 5. route returns 201 with the transfer reference number
```

**Who owns the transaction — decided in Phase 2.** The procedure does, not the
service layer. `START TRANSACTION` inside a procedure that was itself called from an open
transaction *implicitly commits the outer one*, so nesting the two is not merely redundant, it
silently breaks atomicity. Keeping the boundary in exactly one place — the procedure — removes that
whole class of bug. Callers therefore run with autocommit ON and simply `CALL`. The Python
`transaction()` context manager still exists and is used for multi-statement work that has no
procedure behind it, such as creating a customer and their first account together.

**How partial transfers are prevented.** All five writes happen inside one InnoDB transaction, so
either every row is durable or none is. The `EXIT HANDLER` guarantees that any SQL error — a failed
`CHECK`, a foreign-key violation, a deadlock — rolls the whole thing back before the procedure
returns. `SELECT … FOR UPDATE` holds row locks on both accounts for the duration, so two concurrent
transfers out of the same account cannot both read the same starting balance and overdraw it.
Locking both accounts in **ascending `account_id` order** means A→B and B→A running simultaneously
grab the locks in the same sequence and cannot deadlock each other.

## 5. Concurrency and isolation

InnoDB's default isolation level, `REPEATABLE READ`, is kept. Balance updates use
`SELECT … FOR UPDATE` (pessimistic locking) rather than an optimistic read-then-write, because the
critical section is microseconds long and a lost update here means lost money. The lock-ordering
rule in §4 is the deadlock-avoidance strategy.

## 6. Error handling

| Situation | HTTP | JSON body |
|---|---|---|
| bad input | 400 | `{"error": "VALIDATION_ERROR", "message": "...", "field": "amount"}` |
| not logged in | 401 | `{"error": "UNAUTHENTICATED"}` |
| role not permitted | 403 | `{"error": "FORBIDDEN"}` |
| unknown id | 404 | `{"error": "NOT_FOUND"}` |
| insufficient funds / inactive account / duplicate email | 409 | `{"error": "BUSINESS_RULE_VIOLATION", "message": "..."}` |
| unexpected | 500 | generic message; full traceback goes to the log, never to the client |

MySQL `SIGNAL SQLSTATE '45000'` messages raised by stored procedures are mapped to 409 so the
database's own rule violations surface as clean API errors.

## 7. Security posture

- Every statement parameterised — no f-strings or `%` formatting build SQL. Identifiers that must be
  dynamic (e.g. a sort column) are checked against a hard-coded allow-list.
- bcrypt (cost 12) for employee passwords; the hash column is never selected into any view or API
  response.
- Credentials read from environment variables via `.env`; `.gitignore` excludes `.env`.
- The application's MySQL user gets `SELECT, INSERT, UPDATE, EXECUTE` on the schema — not `DROP`,
  not `GRANT`, and not `DELETE` on `transactions`.
- Deletes are soft where money history is involved (`status = 'CLOSED'`), so audit trails survive.
- `audit_logs` records every balance change and status change with the acting employee.
