# Running the Streamlit front end

`streamlit_app.py` replaces the Flask presentation layer. Nothing below it
changed: `app/services/*` and `app/database/db.py` are imported unmodified, and
every money movement still goes through the stored procedures in
`database/04_procedures.sql`. That is the whole point of the boundary
`docs/architecture.md` draws — the UI is swappable, the rules are not.

```
Streamlit pages  bank_ui/views/*.py      widgets, formatting, charts. No SQL.
      |
Service layer    app/services/*.py       validation, unit of work           (unchanged)
      |
Data access      app/database/db.py      pool, parameterised statements     (unchanged)
      |
MySQL 8          CHECK · FK · procedures · triggers · views                 (unchanged)
```

The one addition below the UI is `app/services/integrity_service.py`: read-only
reconciliation and audit queries that back the Integrity & audit screen. It sits
in the service layer for the same reason every other query does — SQL that lives
in a screen is SQL that eventually grows an f-string.

## First-time setup (Windows)

You need **MySQL 8.0** running locally and **Python 3.10+**.

```bat
cd C:\path\to\bank-management-system

REM 1. dependencies
python -m pip install -r requirements.txt

REM 2. configuration
copy .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
REM  paste that into SECRET_KEY in .env, and set DB_PASSWORD
```

Create the database user once, in MySQL Workbench or `mysql -u root -p`:

```sql
CREATE USER 'bank_app'@'localhost' IDENTIFIED BY 'choose-a-strong-password';
GRANT SELECT, INSERT, UPDATE, EXECUTE ON bank_db.* TO 'bank_app'@'localhost';
FLUSH PRIVILEGES;
```

Deliberately **not** granted: `DROP`, `GRANT`, `DELETE` on `transactions`, and
`TRIGGER`. The last one is why the Integrity screen shows a trigger count of 0 —
listing triggers needs that privilege, and the app has no business holding it.
The triggers are there and firing; every audit row on that screen was written by
one.

Then load the schema and the seed data:

```bat
python scripts\setup_db.py --with-seed
```

## Run it

```bat
run_streamlit.bat
```

or directly:

```bat
python -m streamlit run streamlit_app.py
```

It opens on <http://localhost:8501>.

### Demo logins (seeded data)

| Email | Password | Role |
|---|---|---|
| `admin@bmsbank.example.com` | `Password@123` | ADMIN |
| `emp0001@bmsbank.example.com` | `Password@123` | MANAGER |
| `emp0002@bmsbank.example.com` | `Password@123` | TELLER |

Sign in as the teller to see role gating: Integrity & audit disappears from the
sidebar, and the KYC and account-lifecycle controls are replaced by a note
naming the role required. That mirrors `app/utils/decorators.role_required` —
a teller may move money, because that is the job, but may not change the shape
of the book.

## The screens

| Screen | What it demonstrates |
|---|---|
| **Dashboard** | Single-pass aggregate queries, a 12-month deposits-vs-withdrawals series with a 3-month moving average computed by a window function, and net monthly flow. |
| **Teller desk** | Deposit, withdrawal and transfer. Each button is one `CALL`. The refusal messages (insufficient funds, below the product minimum, over the daily limit) come from the procedure's own `SIGNAL SQLSTATE '45000'`, mapped to a readable message by errno in `db.py`. |
| **Customers** | Prefix-only search (a leading wildcard would make `idx_cust_name` unusable), KYC workflow, onboarding, and a hard-delete button that exists to be refused by `ON DELETE RESTRICT`. |
| **Accounts** | Opening an account (the opening deposit goes through `sp_deposit`, so it lands in the ledger and still reconciles), statements with a sargable half-open date range, status changes and closure. |
| **Reports** | `RANK()` vs `ROW_NUMBER()`, `DENSE_RANK()`, CTEs, conditional aggregation, `STDDEV_POP` anomaly detection, and `NOT EXISTS` instead of `NOT IN`. |
| **Integrity & audit** | `vw_account_balance_check` recomputed live, the two-legs-that-cancel check on every completed transfer, and the trigger-written audit trail with before/after JSON. |

## Notes on the implementation

**One connection pool, not one per rerun.** Streamlit re-executes the entire
script on every widget interaction. `bank_ui/core.py` wraps `init_pool()` in
`st.cache_resource`, so the pool is built once for the life of the process; an
uncached version would try to create a second pool named `bank_pool` on every
click and leak MySQL threads.

**Decimal all the way to the screen.** Money stays `Decimal` through the service
layer and is converted to `float` only inside `core.to_df()`, for plotting.
Nothing is ever written back from a float. `core.money()` does Indian digit
grouping (12,34,567.89).

**The account picker is a selectbox, not a text box.** A Streamlit text input
only commits its value on Enter or blur, so the first click on a submit button
was being spent committing the box rather than posting the transaction. A
selectbox commits on selection. Typing digits still filters the list.

**Chart colours were validated, not chosen.** Deposits and withdrawals use
categorical slots 1 and 2 of a palette checked for colour-vision-deficiency
separation (normal-vision ΔE 33.6, protan ΔE 24.7 — well clear of the 15 and 8
floors). Net flow uses a diverging blue/red pair because it encodes polarity,
not magnitude. There is no dual-axis chart anywhere: cumulative customers is
plotted separately from new customers per month rather than sharing an axis,
because two y-scales let you put the crossing point wherever you like.

## Verified

Run end-to-end against MySQL 8.0.46 with the full seed (600 customers, 843
accounts, 56,390 ledger rows): login for all three roles, deposit, withdrawal,
an over-limit withdrawal correctly refused, transfer, account opening, customer
drilldown, statements, every report, and the integrity screen. After the
UI-driven money movements, `vw_account_balance_check` still reported **0
discrepancies across all accounts** and every completed transfer still had
exactly two legs that cancel.
