# Resume Alignment — an honest audit

Your three current bullets, checked line by line against what the code actually
does. Where a claim is weaker than the implementation, that is flagged too — two
of them are.

---

## Claim 1

> *"Designed a relational database schema supporting customer account management
> and transaction processing for 500+ simulated records."*

**Verdict: supported, and significantly understated.**

| What the bullet claims | What exists |
|---|---|
| a relational schema | 10 tables, 13 foreign keys, 24 CHECK constraints, 42 indexes, 5 views, 6 stored procedures, 5 triggers |
| customer account management | full CRUD, KYC workflow, account lifecycle, 3 products |
| transaction processing | append-only ledger, 4 transaction types, 4 channels |
| 500+ simulated records | **600 customers, 843 accounts, 56,390 transactions, 8,926 transfers, 899 beneficiaries — 67,691 rows total** |

**The problem: "500+ records" reads like 500 rows.** You have 67,691, and the
transaction table alone has 56,390. That number matters, because it is the reason
your index benchmarks mean anything — below roughly 10,000 rows MySQL correctly
ignores indexes and any optimisation claim would be noise. Underselling the data
volume undersells the one thing that makes claim 3 credible.

Verify: `SELECT COUNT(*) FROM transactions;`

---

## Claim 2

> *"Developed core banking operations (deposits, withdrawals, transfers) using
> SQL CRUD operations with referential integrity constraints."*

**Verdict: supported, but "SQL CRUD operations" undersells it badly.**

Deposits, withdrawals and transfers are implemented — as **stored procedures with
explicit transaction control**, not CRUD statements:

- `sp_deposit`, `sp_withdraw`, `sp_transfer_funds`, `sp_close_account`
- each owns a transaction with `EXIT HANDLER FOR SQLEXCEPTION → ROLLBACK; RESIGNAL`
- `SELECT ... FOR UPDATE` row locking, acquired in ascending `account_id` order to
  make deadlock structurally impossible
- a transfer writes 5 rows atomically: 1 parent, 2 balance updates, 2 ledger legs

Referential integrity is real and tested: 13 foreign keys, `ON DELETE RESTRICT`
on everything money-bearing, and `test_constraints.py` proves a customer holding
accounts cannot be deleted by issuing the actual `DELETE` and catching MySQL
error 1451.

**Two things the bullet leaves out that are worth more than the bullet:**

1. **A concurrency guarantee you can demonstrate.** Ten threads withdrawing from
   one account: exactly five succeed, balance lands on zero, ledger agrees.
   Opposing transfers under load: no deadlock. And you verified the test has
   teeth — removing the lock ordering reproduces MySQL error 1213.
2. **A reconciliation proof.** `vw_account_balance_check` recomputes every
   balance from the ledger and returns **0 discrepancies across 56,390
   transactions**, asserted by the test suite after concurrent load.

"CRUD operations" describes a to-do app. What you built is transaction control.

Verify: `pytest tests/test_transactions.py tests/test_concurrency.py` (25 tests).

---

## Claim 3

> *"Reduced query execution time by 25% through index optimization and query
> restructuring."*

**Verdict: supported by measurement. Measured 25.8%, not 25%.**

### The actual metric

**Median improvement of 25.8% across eight representative queries**, measured on
56,390 rows with warm caches, 51 samples per query, over three independent runs
of the full suite (25.8%, 30.0%, 25.8%).

| | Result |
|---|---|
| Median across 8 queries | **+25.8%** |
| Mean across 8 queries | +30.1% |
| Best single index (`idx_txn_type_date`) | **+88.4%** — `ALL` over 56,390 rows → `range` over 1,699 |
| Best single rewrite (sargable date range) | **+77.3%** |
| Queries that did not improve | 3 of 8 (the small-table ones) |
| Rewrites that made things worse | 2 of 4 |

Reproduce: `python scripts/benchmark.py --runs 51 --warmup 10`
Full method, `EXPLAIN` plans and negative results: `docs/performance_analysis.md`.

### Where the 25% figure is honest, and where it is fragile

The number is real, but **the median is the least interesting statistic in the
report** and it hides the actual shape of the result:

- The four queries against the 56,390-row `transactions` table improved **28% to
  88%**, repeatably.
- The four against `accounts` (843 rows) and `customers` (600 rows) showed **no
  measurable change** — at that size a full scan is genuinely cheaper.

If an interviewer asks "25% of what?", "the median of eight queries, four of
which didn't move" is a far stronger answer than a bare percentage. And you have
the material to go further: the biggest single win wasn't an index at all, it was
recognising that `YEAR(txn_date) = 2026` is non-sargable.

### One caution

Your first benchmark run reported a query as **87% slower**. Three runs showed it
was noise on a 1.1 ms query. Do not quote any single-run figure — quote the
median across the three runs, which is what `benchmarks/results.json` records.

---

## Summary

| Claim | Verdict | Action |
|---|---|---|
| 1 — schema + 500 records | Supported, **understated** | Say 56,000 transactions, not "500+ records" |
| 2 — deposits/withdrawals/transfers, CRUD, RI | Supported, **understated** | Say ACID transactions and row locking, not CRUD |
| 3 — 25% via indexing + restructuring | **Supported: measured 25.8%** | Keep, but be ready to say "median of 8 queries" |

**Nothing needs removing. Two bullets need strengthening.**

---

## Rewritten bullets — ATS-friendly, and every word verifiable

### Option A — three lines (drop-in replacement)

> **Bank Management System** — MySQL 8, SQL, Python, Flask, Database Design
>
> - Designed a normalized 3NF MySQL schema (10 tables, 13 foreign keys, 24 CHECK
>   constraints, 5 views, 6 stored procedures) processing **56,000+ transactions**
>   across 843 accounts, with referential integrity preventing orphaned financial
>   records.
> - Implemented ACID-compliant deposit, withdrawal and fund-transfer operations
>   using stored procedures with row-level locking (`SELECT FOR UPDATE`) and
>   deadlock-safe lock ordering; validated with **143 automated tests** including
>   multi-threaded concurrency cases, achieving **zero balance discrepancies**
>   under concurrent load.
> - Reduced query execution time by a **median of 25.8%** (up to 88%) through
>   composite index design and sargable query rewrites, validated with
>   `EXPLAIN` analysis and benchmarking across 51 samples per query.

### Option B — four lines, adds the analytics angle (**recommended for Data / Business Analyst roles**)

> **Bank Management System** — MySQL 8, SQL, Python, Flask, Database Design
>
> - Designed a normalized 3NF MySQL schema (10 tables, 13 foreign keys, 24 CHECK
>   constraints, 5 views, 6 stored procedures) processing **56,000+ transactions**
>   across 843 accounts and 600 customers.
> - Implemented ACID-compliant deposit, withdrawal and transfer operations using
>   stored procedures with row-level locking and deadlock-safe lock ordering;
>   verified **zero balance discrepancies** across 56,000 transactions via an
>   automated ledger-reconciliation query.
> - Built **12 analytical SQL queries** using CTEs, window functions
>   (`RANK`, `LAG`, moving averages) and conditional aggregation; identified that
>   **transactions per active account fell 8.8 → 3.5** while the customer base
>   tripled, surfacing an engagement gap invisible in either metric alone.
> - Reduced query execution time by a **median of 25.8%** (up to 88%) through
>   composite index design and sargable query rewrites, validated with `EXPLAIN`
>   plans and 51-sample benchmarks.

### Option C — two lines, if space is tight

> **Bank Management System** — MySQL 8, SQL, Python, Flask
>
> - Designed a normalized MySQL schema (10 tables, 24 CHECK constraints, 6 stored
>   procedures) and implemented ACID-compliant banking transactions with
>   row-level locking, processing **56,000+ records** with **zero balance
>   discrepancies** across 143 automated tests.
> - Built 12 analytical SQL queries (CTEs, window functions) and reduced query
>   execution time by a **median of 25.8%** through composite indexing and
>   sargable query rewrites, validated with `EXPLAIN` and benchmarking.

---

### Keyword coverage for ATS

Present across all options: *MySQL, SQL, Database Design, Normalization, 3NF,
Stored Procedures, Triggers, Views, Indexing, Query Optimization, ACID,
Transactions, Referential Integrity, CTEs, Window Functions, Joins, Aggregation,
Python, Flask, REST API, Data Analysis, Automated Testing*.

Avoided: anything not in the repository. No Docker, no AWS, no Power BI, no
Tableau, no "big data", no "machine learning", no team-size or user-count claims.

---

## Claims you must NOT make

Tempting, and unsupported by this repository:

- ❌ "Handled X concurrent users" — never load-tested with concurrent users.
- ❌ "Deployed to production" / "Deployed on AWS" — it runs locally.
- ❌ "Improved performance by 88%" as the headline — that is one query, not the
  system. The honest headline is 25.8% median.
- ❌ "Real-time fraud detection" — the outlier query is a batch statistical
  threshold, not a real-time system.
- ❌ "Processed real banking data" — every row is Faker-generated and fictional.
- ❌ "Reduced costs by …" — nothing about cost was measured.
- ❌ "Led a team" — solo project.

---

## If you are asked to prove any of it

Every number above is reproducible from a clean clone in under five minutes:

```bash
python scripts/generate_seed.py       # 67,691 rows, fixed seed → identical every time
python scripts/setup_db.py --with-seed
python scripts/verify_schema.py       # 38 database-level checks
pytest                                # 143 tests
python scripts/benchmark.py           # the 25.8% figure
python scripts/run_analytics.py       # the 12 business queries
```

Being able to say "run this and you'll get the same number" is worth more in an
interview than any adjective on the CV.
