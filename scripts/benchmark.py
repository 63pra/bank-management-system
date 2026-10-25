#!/usr/bin/env python3
"""Measure what the indexes in database/02_indexes.sql are actually worth.

    python scripts/benchmark.py                  # full run, writes benchmarks/results.json
    python scripts/benchmark.py --runs 40        # more samples

METHOD -- the parts that make the numbers trustworthy:

  * A DEDICATED DATABASE (bank_db_bench) is built twice from the same seed:
    once WITHOUT 02_indexes.sql, once with. Nothing else differs, so the
    difference is attributable to the indexes and to nothing else.

  * WARM-UP RUNS ARE DISCARDED. The first execution of a query pays for
    reading pages off disk into the InnoDB buffer pool. Comparing a cold
    "before" against a warm "after" would manufacture an improvement out of
    caching. Both states are measured warm.

  * MEDIAN, NOT MEAN. One scheduler hiccup skews a mean badly at millisecond
    scale. The median is the honest middle. The p95 is reported too, because a
    median that improves while p95 does not is worth knowing about.

  * EXPLAIN IS CAPTURED BOTH TIMES, so the write-up can show *why* a query got
    faster (const/ref instead of ALL, no filesort, fewer rows examined) rather
    than only asserting that it did.

  * QUERY RESTRUCTURING IS MEASURED SEPARATELY from indexing, at a FIXED index
    state. Otherwise a rewrite and an index would take credit for each other.

  * NEGATIVE RESULTS ARE KEPT. If an index makes something slower or does
    nothing, that goes in the report. The point is a measurement, not a
    number that matches a CV.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mysql.connector                                          # noqa: E402

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

BENCH_DB = "bank_db_bench"
OUT_DIR = ROOT / "benchmarks"


def admin_sql(sql: str, database: str | None = None) -> None:
    """DDL / bulk load through the mysql client (it understands DELIMITER)."""
    cmd = ["mysql", f"--host={os.getenv('DB_HOST', '127.0.0.1')}",
           f"--port={os.getenv('DB_PORT', '3306')}",
           f"--user={os.getenv('BENCH_DB_USER', os.getenv('DB_USER', 'root'))}"]
    if database:
        cmd.append(database)
    env = os.environ.copy()
    pw = os.getenv("BENCH_DB_PASSWORD", os.getenv("DB_PASSWORD", ""))
    if pw:
        env["MYSQL_PWD"] = pw
    p = subprocess.run(cmd, input=sql, text=True, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[:800])


def connect():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("BENCH_DB_USER", os.getenv("DB_USER", "root")),
        password=os.getenv("BENCH_DB_PASSWORD", os.getenv("DB_PASSWORD", "")),
        database=BENCH_DB, autocommit=True)


def build(with_indexes: bool) -> None:
    files = ["01_schema.sql"]
    if with_indexes:
        files.append("02_indexes.sql")
    files += ["03_views.sql", "04_procedures.sql", "05_triggers.sql", "06_seed.sql"]

    for name in files:
        sql = (ROOT / "database" / name).read_text(encoding="utf-8")
        sql = sql.replace("bank_db", BENCH_DB)
        admin_sql(sql)


# =============================================================================
#  The queries. Each is something the application actually runs.
# =============================================================================
QUERIES: list[dict] = [
    {
        "id": "B1",
        "name": "Account statement — newest 20 for one account",
        "why": "The single hottest read path: it backs the account-detail page "
               "and every statement view.",
        "sql": """
            SELECT transaction_id, reference_no, txn_type, amount,
                   balance_after, txn_date
              FROM transactions
             WHERE account_id = %s
             ORDER BY txn_date DESC
             LIMIT 20""",
        "params": (41,),
        "index": "idx_txn_account_date (account_id, txn_date DESC)",
    },
    {
        "id": "B2",
        "name": "Monthly deposit/withdrawal totals over a 3-month range",
        "why": "Backs the dashboard trend chart. Scans a date window across "
               "every account, so the per-account FK index cannot help it.",
        "sql": """
            SELECT CONCAT(YEAR(txn_date), '-', LPAD(MONTH(txn_date), 2, '0')) AS m,
                   COUNT(*) AS n,
                   SUM(CASE WHEN txn_type = 'DEPOSIT'    THEN amount ELSE 0 END) AS dep,
                   SUM(CASE WHEN txn_type = 'WITHDRAWAL' THEN amount ELSE 0 END) AS wdr
              FROM transactions
             WHERE txn_date >= '2026-01-01' AND txn_date < '2026-04-01'
             GROUP BY m
             ORDER BY m""",
        "params": (),
        "index": "idx_txn_date (txn_date)",
    },
    {
        "id": "B3",
        "name": "Filtered statement — one account, one type, one date range",
        "why": "The /api/accounts/<id>/transactions filter path.",
        "sql": """
            SELECT transaction_id, reference_no, amount, balance_after, txn_date
              FROM transactions
             WHERE account_id = %s
               AND txn_type = 'WITHDRAWAL'
               AND txn_date >= '2026-01-01'
               AND txn_date <  '2026-07-01'
             ORDER BY txn_date DESC
             LIMIT 25""",
        "params": (41,),
        "index": "idx_txn_acct_type_date (account_id, txn_type, txn_date)",
    },
    {
        "id": "B4",
        "name": "Deposit vs withdrawal split for one month",
        "why": "Conditional aggregation filtered by type and period — the "
               "reports page.",
        "sql": """
            SELECT txn_type, COUNT(*) AS n, SUM(amount) AS total, AVG(amount) AS avg_amt
              FROM transactions
             WHERE txn_type IN ('DEPOSIT', 'WITHDRAWAL')
               AND txn_date >= '2026-06-01' AND txn_date < '2026-07-01'
             GROUP BY txn_type""",
        "params": (),
        "index": "idx_txn_type_date (txn_type, txn_date)",
    },
    {
        "id": "B5",
        "name": "Active accounts and balance per branch",
        "why": "Dashboard tile and the branch report.",
        "sql": """
            SELECT branch_id, COUNT(*) AS n, SUM(balance) AS total
              FROM accounts
             WHERE status = 'ACTIVE'
             GROUP BY branch_id""",
        "params": (),
        "index": "idx_acct_branch_status (branch_id, status)",
    },
    {
        "id": "B5b",
        "name": "Active accounts for ONE branch (filtered, not aggregated)",
        "why": "The fair test for idx_acct_branch_status. B5 scans every branch, "
               "which is the one access pattern a composite index cannot help. "
               "This is what the index was actually added for.",
        "sql": """
            SELECT account_id, account_number, balance
              FROM accounts
             WHERE branch_id = %s AND status = 'ACTIVE'""",
        "params": (3,),
        "index": "idx_acct_branch_status (branch_id, status)",
    },
    {
        "id": "B6",
        "name": "Customer search by surname prefix",
        "why": "The customers-page search box.",
        "sql": """
            SELECT customer_id, customer_code, first_name, last_name, city
              FROM customers
             WHERE last_name LIKE 'S%'
             ORDER BY last_name, first_name
             LIMIT 25""",
        "params": (),
        "index": "idx_cust_name (last_name, first_name)",
    },
    {
        "id": "B7",
        "name": "A customer's active accounts",
        "why": "Customer-detail page. Tests whether widening the FK index with "
               "`status` earns its keep.",
        "sql": """
            SELECT account_id, account_number, balance
              FROM accounts
             WHERE customer_id = %s AND status = 'ACTIVE'""",
        "params": (41,),
        "index": "idx_acct_customer_status (customer_id, status)",
    },
]

# Rewrites measured at a FIXED index state (indexes present, both sides).
# This isolates "query restructuring" from "index optimisation" so neither can
# borrow the other's improvement.
REWRITES: list[dict] = [
    {
        "id": "R1",
        "name": "Date filter: YEAR()/MONTH() on the column vs a half-open range",
        "problem": "Wrapping an indexed column in a function makes the predicate "
                   "non-sargable -- the optimiser cannot use the index and must "
                   "evaluate the function for every row in the table.",
        "before": """
            SELECT COUNT(*), SUM(amount)
              FROM transactions
             WHERE YEAR(txn_date) = 2026 AND MONTH(txn_date) = 6""",
        "after": """
            SELECT COUNT(*), SUM(amount)
              FROM transactions
             WHERE txn_date >= '2026-06-01' AND txn_date < '2026-07-01'""",
        "params": (),
    },
    {
        "id": "R2",
        "name": "Transfer history: OR across two columns vs UNION ALL",
        "problem": "`WHERE from_account_id = ? OR to_account_id = ?` cannot use "
                   "one index for both sides, so the optimiser falls back to an "
                   "index merge or a full scan. Two index scans UNIONed are "
                   "usually cheaper -- and this is exactly why the ledger stores "
                   "a transfer as two rows instead of one.",
        "before": """
            SELECT transfer_id, transfer_ref, amount, initiated_at
              FROM transfers
             WHERE from_account_id = 41 OR to_account_id = 41
             ORDER BY initiated_at DESC
             LIMIT 25""",
        "after": """
            SELECT * FROM (
                SELECT transfer_id, transfer_ref, amount, initiated_at
                  FROM transfers WHERE from_account_id = 41
                UNION ALL
                SELECT transfer_id, transfer_ref, amount, initiated_at
                  FROM transfers WHERE to_account_id = 41
            ) x
             ORDER BY initiated_at DESC
             LIMIT 25""",
        "params": (),
    },
    {
        "id": "R3",
        "name": "Statement join: SELECT * from the 4-table view vs a narrow SELECT",
        "problem": "Selecting every column of a wide view forces MySQL to "
                   "materialise columns nothing will read, and rules out any "
                   "covering-index plan.",
        "before": """
            SELECT * FROM vw_transaction_summary
             WHERE account_id = 41
             ORDER BY txn_date DESC LIMIT 20""",
        "after": """
            SELECT transaction_id, reference_no, txn_type, amount,
                   balance_after, txn_date
              FROM transactions
             WHERE account_id = 41
             ORDER BY txn_date DESC LIMIT 20""",
        "params": (),
    },
    {
        "id": "R4",
        "name": "Customers with no withdrawals: NOT IN vs NOT EXISTS",
        "problem": "Besides the NULL-semantics trap, a NOT IN over a large "
                   "subquery result often materialises the whole set. NOT EXISTS "
                   "lets the optimiser stop at the first match per row.",
        "before": """
            SELECT COUNT(*) FROM accounts a
             WHERE a.account_id NOT IN (
                 SELECT t.account_id FROM transactions t
                  WHERE t.txn_type = 'WITHDRAWAL')""",
        "after": """
            SELECT COUNT(*) FROM accounts a
             WHERE NOT EXISTS (
                 SELECT 1 FROM transactions t
                  WHERE t.account_id = a.account_id
                    AND t.txn_type = 'WITHDRAWAL')""",
        "params": (),
    },
]


def time_query(cur, sql: str, params, runs: int, warmup: int) -> dict:
    for _ in range(warmup):
        cur.execute(sql, params)
        cur.fetchall()

    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        cur.execute(sql, params)
        cur.fetchall()
        samples.append((time.perf_counter() - start) * 1000.0)

    samples.sort()
    return {
        "median_ms": round(statistics.median(samples), 3),
        "mean_ms": round(statistics.fmean(samples), 3),
        "min_ms": round(samples[0], 3),
        "p95_ms": round(samples[min(len(samples) - 1, int(len(samples) * 0.95))], 3),
        "runs": runs,
    }


def explain(cur, sql: str, params) -> dict:
    cur.execute("EXPLAIN FORMAT=JSON " + sql, params)
    plan = json.loads(cur.fetchone()[0])
    cur.execute("EXPLAIN " + sql, params)
    rows = cur.fetchall()
    cols = [c[0] for c in cur.description]
    tabular = [dict(zip(cols, r)) for r in rows]
    return {"tabular": tabular, "json": plan}


def summarise_plan(tabular: list[dict]) -> str:
    parts = []
    for row in tabular:
        access = row.get("type") or "?"
        key = row.get("key") or "NONE"
        rows_n = row.get("rows")
        extra = row.get("Extra") or ""
        bit = f"{row.get('table') or '-'}: type={access} key={key} rows={rows_n}"
        if "filesort" in extra.lower():
            bit += " +filesort"
        if "temporary" in extra.lower():
            bit += " +temptable"
        if "index condition" in extra.lower():
            bit += " +ICP"
        parts.append(bit)
    return " | ".join(parts)


def measure(with_indexes: bool, runs: int, warmup: int) -> dict:
    conn = connect()
    cur = conn.cursor()
    out = {}
    for q in QUERIES:
        plan = explain(cur, q["sql"], q["params"])
        timing = time_query(cur, q["sql"], q["params"], runs, warmup)
        out[q["id"]] = {"timing": timing,
                        "plan_summary": summarise_plan(plan["tabular"]),
                        "plan": plan["tabular"]}
    cur.close()
    conn.close()
    return out


def measure_rewrites(runs: int, warmup: int) -> dict:
    conn = connect()
    cur = conn.cursor()
    out = {}
    for r in REWRITES:
        before_plan = explain(cur, r["before"], r["params"])
        after_plan = explain(cur, r["after"], r["params"])
        before = time_query(cur, r["before"], r["params"], runs, warmup)
        after = time_query(cur, r["after"], r["params"], runs, warmup)
        gain = (before["median_ms"] - after["median_ms"]) / before["median_ms"] * 100
        out[r["id"]] = {
            "before": before, "after": after,
            "improvement_pct": round(gain, 1),
            "before_plan": summarise_plan(before_plan["tabular"]),
            "after_plan": summarise_plan(after_plan["tabular"]),
        }
    cur.close()
    conn.close()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=25)
    ap.add_argument("--warmup", type=int, default=5)
    args = ap.parse_args()

    if not (ROOT / "database" / "06_seed.sql").exists():
        print("database/06_seed.sql is missing. Run scripts/generate_seed.py first.")
        return 1

    OUT_DIR.mkdir(exist_ok=True)

    print(f"Building {BENCH_DB} WITHOUT the optional indexes (baseline) ...")
    build(with_indexes=False)
    conn = connect(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM transactions")
    n_txn = cur.fetchone()[0]
    cur.execute("""SELECT COUNT(DISTINCT TABLE_NAME, INDEX_NAME)
                   FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = %s""",
                (BENCH_DB,))
    idx_before = cur.fetchone()[0]
    cur.close(); conn.close()
    print(f"  {n_txn:,} transactions, {idx_before} indexes")

    print(f"Measuring baseline ({args.runs} runs, {args.warmup} warm-up) ...")
    before = measure(False, args.runs, args.warmup)

    print(f"Rebuilding {BENCH_DB} WITH the optional indexes ...")
    build(with_indexes=True)
    conn = connect(); cur = conn.cursor()
    cur.execute("""SELECT COUNT(DISTINCT TABLE_NAME, INDEX_NAME)
                   FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = %s""",
                (BENCH_DB,))
    idx_after = cur.fetchone()[0]
    cur.close(); conn.close()
    print(f"  {idx_after} indexes")

    print("Measuring optimised ...")
    after = measure(True, args.runs, args.warmup)

    print("Measuring query rewrites (fixed index state) ...")
    rewrites = measure_rewrites(args.runs, args.warmup)

    results = {"dataset": {"transactions": n_txn,
                           "indexes_before": idx_before,
                           "indexes_after": idx_after},
               "config": {"runs": args.runs, "warmup": args.warmup},
               "queries": [], "rewrites": []}

    print(f"\n{'ID':<4} {'Query':<52} {'before':>9} {'after':>9} {'change':>9}")
    print("-" * 88)
    gains = []
    for q in QUERIES:
        b = before[q["id"]]["timing"]["median_ms"]
        a = after[q["id"]]["timing"]["median_ms"]
        gain = (b - a) / b * 100 if b else 0.0
        gains.append(gain)
        results["queries"].append({
            **{k: q[k] for k in ("id", "name", "why", "index")},
            "sql": " ".join(q["sql"].split()),
            "before": before[q["id"]]["timing"],
            "after": after[q["id"]]["timing"],
            "before_plan": before[q["id"]]["plan_summary"],
            "after_plan": after[q["id"]]["plan_summary"],
            "improvement_pct": round(gain, 1),
        })
        print(f"{q['id']:<4} {q['name'][:52]:<52} {b:>8.3f}ms {a:>8.3f}ms {gain:>8.1f}%")

    print("-" * 88)
    print(f"{'':4} {'MEDIAN IMPROVEMENT ACROSS QUERIES':<52} "
          f"{'':>9} {'':>9} {statistics.median(gains):>8.1f}%")
    print(f"{'':4} {'MEAN IMPROVEMENT ACROSS QUERIES':<52} "
          f"{'':>9} {'':>9} {statistics.fmean(gains):>8.1f}%")

    print(f"\n{'ID':<4} {'Rewrite':<52} {'before':>9} {'after':>9} {'change':>9}")
    print("-" * 88)
    for r in REWRITES:
        d = rewrites[r["id"]]
        results["rewrites"].append({
            **{k: r[k] for k in ("id", "name", "problem")},
            "before_sql": " ".join(r["before"].split()),
            "after_sql": " ".join(r["after"].split()),
            **d,
        })
        print(f"{r['id']:<4} {r['name'][:52]:<52} "
              f"{d['before']['median_ms']:>8.3f}ms {d['after']['median_ms']:>8.3f}ms "
              f"{d['improvement_pct']:>8.1f}%")

    results["summary"] = {
        "median_index_improvement_pct": round(statistics.median(gains), 1),
        "mean_index_improvement_pct": round(statistics.fmean(gains), 1),
        "best_index_improvement_pct": round(max(gains), 1),
        "worst_index_improvement_pct": round(min(gains), 1),
    }

    path = OUT_DIR / "results.json"
    path.write_text(json.dumps(results, indent=2))
    print(f"\nWrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
