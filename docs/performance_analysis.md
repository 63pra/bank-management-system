# Performance Analysis — Index Optimisation and Query Restructuring

**Headline result: a median improvement of 25.8% across eight representative
queries** (range 25.8%–30.0% over three independent runs), with the largest
single index win at 88.4% and the largest single query rewrite at 77.3%.

Two queries got measurably *worse* or showed no benefit. Those are reported here
too. Everything below was measured; nothing was estimated.

Reproduce with:

```bash
python scripts/benchmark.py --runs 51 --warmup 10
```

Raw output, including full `EXPLAIN` plans, is written to `benchmarks/results.json`.

---

## 1. Method

Getting a believable number out of a benchmark is harder than running one, so the
method matters more than the result.

| Decision | Why |
|---|---|
| **A dedicated database, built twice** | `bank_db_bench` is created from the same `06_seed.sql` twice — once without `02_indexes.sql`, once with. Nothing else differs, so any difference is attributable to the indexes and to nothing else. |
| **Warm-up runs discarded (10)** | The first execution of a query pays to read pages off disk into the InnoDB buffer pool. Timing a cold "before" against a warm "after" manufactures an improvement out of caching. Both states are measured warm. |
| **51 timed runs, median reported** | At millisecond scale one scheduler hiccup wrecks a mean. p95 is recorded alongside, because a median that improves while p95 does not is worth knowing about. |
| **The whole suite repeated 3×** | A single run is an anecdote. Repeating it exposes which results are stable and which are noise — and it caught one (see §5). |
| **`EXPLAIN` captured in both states** | So the write-up can show *why* something got faster — access type, key chosen, rows examined, filesort — instead of only asserting that it did. |
| **Rewrites measured at a fixed index state** | Query restructuring is timed with the indexes present on *both* sides. Otherwise an index and a rewrite would take credit for each other's gains. |
| **No query cache to defeat** | MySQL 8.0 removed the query cache entirely, so there is nothing to disable. (On MySQL 5.7 this benchmark would need `SQL_NO_CACHE`, and forgetting it is a classic way to produce a fake 99% improvement.) |

**Environment.** MySQL 8.0.46 on Ubuntu 24.04, default `innodb_buffer_pool_size`
(128 MB — the whole dataset fits, so this measures CPU and page-access work, not
disk I/O). Dataset: 600 customers, 843 accounts, **56,390 transactions**, 8,926
transfers.

**Baseline is not "no indexes".** It is the schema with primary keys, `UNIQUE`
constraints, and the single-column indexes InnoDB creates automatically for every
foreign key — 34 indexes. The optimised state adds the 8 deliberate composites
from `02_indexes.sql`, for 42. Benchmarking against a genuinely index-free table
would be dishonest, because that schema could never exist: InnoDB requires an
index on every foreign-key column.

---

## 2. Results — index optimisation

| ID | Query | Before (median) | After (median) | Change |
|---|---|---|---|---|
| B4 | Deposit vs withdrawal split for one month | 24.484 ms | 2.842 ms | **+88.4%** |
| B6 | Customer search by surname prefix | 0.810 ms | 0.492 ms | **+39.3%** |
| B3 | Filtered statement — account + type + date range | 0.577 ms | 0.400 ms | **+30.7%** |
| B2 | Monthly totals over a 3-month range | 23.044 ms | 16.466 ms | **+28.5%** |
| B7 | A customer's active accounts | 0.343 ms | 0.264 ms | +23.0% |
| B1 | Account statement — newest 20 for one account | 0.711 ms | 0.604 ms | +15.0% |
| B5 | Active accounts + balance per branch (all branches) | 1.225 ms | 1.119 ms | +8.7% |
| B5b | Active accounts for **one** branch | 1.059 ms | 0.979 ms | +7.6% |
| | **Median across all eight** | | | **+25.8%** |
| | **Mean across all eight** | | | +30.1% |

### Stability across three runs

| ID | Run 1 | Run 2 | Run 3 | Verdict |
|---|---|---|---|---|
| B4 | +87.4% | +87.6% | +88.4% | **rock solid** |
| B2 | +28.4% | +28.4% | +28.5% | **rock solid** |
| B6 | +33.9% | +34.3% | +39.3% | solid |
| B3 | +40.1% | +36.7% | +30.7% | solid, wide |
| B1 | +23.2% | +31.6% | +15.0% | real but noisy |
| B7 | +14.1% | −2.1% | +23.0% | **noise** |
| B5 | −2.4% | −1.4% | +8.7% | **noise** |
| B5b | +4.9% | +0.2% | +7.6% | **noise** |
| **Median** | **25.8%** | **30.0%** | **25.8%** | |

The pattern is the honest story: **the four queries that touch the 56,390-row
`transactions` table improve substantially and repeatably. The four that touch the
843-row `accounts` and 600-row `customers` tables are lost in measurement noise**,
because a sub-millisecond query is dominated by connection and parse overhead
rather than by data access. That is a statement about table size, not about the
indexes — and it is exactly why §7 of `database_design.md` argued for 50,000 seeded
transactions rather than 5,000.

---

## 3. Query-by-query analysis

### B4 — Deposit vs withdrawal split for one month · **+88.4%**

```sql
SELECT txn_type, COUNT(*), SUM(amount), AVG(amount)
  FROM transactions
 WHERE txn_type IN ('DEPOSIT','WITHDRAWAL')
   AND txn_date >= '2026-06-01' AND txn_date < '2026-07-01'
 GROUP BY txn_type;
```

| | Access type | Key | Rows examined | Extra |
|---|---|---|---|---|
| **Before** | `ALL` | *none* | **56,390** | Using temporary |
| **After** | `range` | `idx_txn_type_date` | **1,699** | Using index condition |

**Problem.** No index led with `txn_type`, so MySQL had no way in and read every
row in the table, then built a temporary table to group.

**Fix.** `idx_txn_type_date (txn_type, txn_date)` — equality column first, range
column second.

**Why it works.** Rows examined drop 33× (56,390 → 1,699) and the temporary table
disappears. This is the largest and most repeatable win in the suite, and it is
the clearest example of the general rule: **the improvement comes from not reading
rows, not from reading them faster.**

### B2 — Monthly totals over a 3-month range · **+28.5%**

| | Access type | Key | Rows examined | Extra |
|---|---|---|---|---|
| **Before** | `ALL` | *none* | **56,390** | filesort + temporary |
| **After** | `range` | `idx_txn_date` | **7,452** | filesort + temporary + ICP |

**Why only 28% when rows examined fell 7.6×?** Because the remaining cost is the
`GROUP BY` — building the month buckets with `CONCAT(YEAR(...), LPAD(MONTH(...)))`
still needs a temporary table and a sort, and the index cannot help with that.
The scan got much cheaper; the aggregation did not change. **A 7× reduction in
rows examined bought a 1.4× reduction in time**, and understanding why is more
useful than the number itself.

### B6 — Customer search by surname prefix · **+39.3%**

| | Access type | Key | Rows examined | Extra |
|---|---|---|---|---|
| **Before** | `ALL` | *none* | **600** | filesort |
| **After** | `range` | `idx_cust_name` | **93** | index condition |

`LIKE 'S%'` is sargable — a trailing wildcard is a range scan on the index. The
filesort also disappears, because `idx_cust_name (last_name, first_name)` is
already stored in the requested sort order. `LIKE '%s%'` would defeat this
entirely and fall back to the full scan.

### B3 — Filtered statement · **+30.7%**

| | Access type | Key | Rows examined | Extra |
|---|---|---|---|---|
| **Before** | `ref` | `fk_txn_account` | 164 | filesort |
| **After** | `range` | `idx_txn_acct_type_date` | **4** | index condition |

The FK index found the account's 164 rows, then MySQL filtered type and date in
memory and sorted. The three-column composite narrows it to **4 rows at the index
level** and returns them already ordered.

### B1 — Account statement, newest 20 · +15.0% (noisy: 15–32%)

| | Access type | Key | Rows examined | Extra |
|---|---|---|---|---|
| **Before** | `ref` | `fk_txn_account` | 164 | **filesort** |
| **After** | `ref` | `idx_txn_account_date` | 164 | *(none)* |

**The filesort disappears** — that part is structural and visible in every run.
Rows examined are unchanged, because both indexes locate the same 164 rows; the
gain is purely from not sorting them. At 164 rows a sort is cheap, which is why
the measured gain swings between 15% and 32%. **At 100× the history per account
this would be the single most valuable index in the schema**, and the plan change
(filesort → no filesort) is the evidence, not the millisecond figure.

### B5 / B5b / B7 — the accounts table · no measurable effect

All three sit between 0.26 ms and 1.2 ms and move by less than the run-to-run
variance. `EXPLAIN` shows the plans barely change: B5 does a full index scan of
843 rows either way, because neither index covers `SUM(balance)` and the optimiser
must visit the clustered index regardless.

**Conclusion, stated plainly: at 843 rows these indexes do not pay for
themselves today.** They are kept because (a) the access patterns they serve —
a customer's accounts, a branch's accounts — grow linearly with the bank while the
queries stay identical, and (b) they *replace* rather than supplement the
auto-created FK indexes, so the write cost is unchanged. If `accounts` were never
going to exceed a few thousand rows, dropping them would be the right call.

---

## 4. Results — query restructuring (indexes fixed on both sides)

| ID | Rewrite | Before | After | Change |
|---|---|---|---|---|
| R1 | `YEAR()/MONTH()` on the column → half-open range | 12.324 ms | 2.803 ms | **+77.3%** |
| R3 | `SELECT *` from a 4-table view → narrow select on the base table | 0.989 ms | 0.549 ms | **+44.5%** |
| R4 | `NOT IN` → `NOT EXISTS` | 20.502 ms | 21.060 ms | −2.7% |
| R2 | `OR` across two columns → `UNION ALL` | 0.661 ms | 0.805 ms | −21.8% |

### R1 — the sargability rewrite · **+77.3%** (76.5 / 76.6 / 77.3 across three runs)

```sql
-- before: index unusable
WHERE YEAR(txn_date) = 2026 AND MONTH(txn_date) = 6
-- after: plain range on the indexed column
WHERE txn_date >= '2026-06-01' AND txn_date < '2026-07-01'
```

| | Access type | Key | Rows examined |
|---|---|---|---|
| **Before** | `ALL` | *none* | **56,390** |
| **After** | `range` | `idx_txn_date` | **2,491** |

Wrapping an indexed column in a function makes the predicate **non-sargable**: the
index stores `txn_date`, not `YEAR(txn_date)`, so the optimiser cannot seek and
must evaluate the function once per row. This is the most valuable single thing in
this document, because the slow version is the one most people write first, it
returns correct results, and nothing warns you. The rewrite is also the reason
`sp_withdraw`'s daily-limit check uses `txn_date >= CURDATE() AND txn_date <
CURDATE() + INTERVAL 1 DAY` rather than `DATE(txn_date) = CURDATE()`.

*(An alternative fix is a functional index on `(YEAR(txn_date), MONTH(txn_date))`,
supported from MySQL 8.0.13. Rewriting the predicate is better here: one index on
the raw column serves every date range, not just year-plus-month.)*

### R3 — narrow the projection · **+44.5%**

Selecting all 21 columns of `vw_transaction_summary` executes a six-table join
(`accounts`, `customers`, `branches`, plus `LEFT JOIN` to `accounts` again and to
`employees`) to produce columns the statement view never displays. Selecting the
six needed columns straight from `transactions` reduces the plan to a single `ref`
lookup. **The view is not the problem — `SELECT *` from it is.** The view is still
the right tool where the customer name is genuinely needed.

### R4 — `NOT IN` → `NOT EXISTS` · **no speed benefit, and that is the finding**

The two plans are **byte-for-byte identical**: MySQL 8's optimiser rewrites the
`NOT IN` subquery into the same anti-semijoin (`<subquery2>` with an
`auto_distinct_key`). The −2.7% is noise.

This one is worth keeping precisely because it is a *negative* result. The rewrite
still matters — but for **correctness, not performance**. If the subquery can
return a single `NULL`, `NOT IN` evaluates to `UNKNOWN` for every row and the query
silently returns **zero rows**. It is one of the nastiest bugs in SQL because it
fails quietly. Recommending `NOT EXISTS` "because it is faster" would be repeating
folklore that this measurement disproves on MySQL 8.

### R2 — `OR` → `UNION ALL` · **−21.8%, the rewrite is worse**

Expected the `OR` to force a scan. It did not: MySQL chose an **index merge** across
`idx_transfer_from_date` and `idx_transfer_to_date` and handled it well. The manual
`UNION ALL` forces a derived table that must be materialised and then sorted,
which costs more than the merge it replaced.

**Kept in the report as a correction to my own reasoning.** The design note in
`database_design.md` §2.7 — that storing a transfer as two ledger rows avoids an
`OR` across two columns — is still right for `transactions`, where the table is 56,390
rows and a merge would be expensive. It is *not* supported by this measurement on
`transfers` at 8,926 rows. Optimiser behaviour is a thing to measure, not to assume.

---

## 5. What the first run got wrong

The first benchmark pass reported **B5 at −87.2%** — apparently a catastrophic
regression from adding an index. Repeating the suite twice more gave −1.4% and
+8.7% for the same query.

The −87% was noise on a 1.1 ms query: a single slow sample moved the median of a
25-run sample set. Two things fixed it — raising the sample count from 25 to 51,
and running the entire suite three times instead of once.

Had that first number been written up, this document would contain a confident,
completely false claim about composite indexes harming aggregate queries. **The
lesson is the one every benchmark teaches: a single run of a fast query measures
your machine's mood, not your database.**

---

## 6. The cost side

Indexes are not free, and a report that only counts the wins is not an analysis.

| | Before | After |
|---|---|---|
| Indexes in the schema | 34 | 42 |
| Seed load time (56,390 transactions, bulk insert) | ~2.7 s | ~3.1 s |

Eight added indexes cost roughly **15% more time on bulk insert**. Four of the
eight *replace* an auto-created FK index rather than adding to it (InnoDB adopts a
composite that leads with the FK column and discards the narrow one — see
`02_indexes.sql`), so the true marginal cost is lower than the count suggests.

For this workload the trade is clearly worth it: a banking system reads its ledger
far more often than it writes to it. A high-ingest system — event logging,
telemetry — would weigh it the other way.

---

## 7. What this supports on a CV

The resume line reads: *"Reduced query execution time by 25% through index
optimisation and query restructuring."*

**Measured: a median of 25.8% across eight representative queries** (25.8%, 30.0%,
25.8% across three independent runs of 51 samples each). So the claim is
supported — but the median is the least interesting number in this document, and
the honest version to say out loud in an interview is:

> "I benchmarked eight queries the application actually runs, before and after,
> on 56,000 rows with warm caches and 51 samples each. The median improvement was
> about 26%. But the median hides the real story: the four queries against the
> large table improved 28% to 88%, and the four against small tables didn't move
> at all — at 800 rows a full scan is genuinely cheaper than an index lookup.
> The single biggest win wasn't an index at all: rewriting `YEAR(txn_date) = 2026`
> as a date range made that query 77% faster, because a function on an indexed
> column makes the predicate non-sargable. And two of my rewrites made things
> worse or did nothing, which I kept in the report — one of them disproved a
> piece of SQL folklore I'd have repeated otherwise."

That answer demonstrates measurement, interpretation, and intellectual honesty.
"I made it 25% faster" demonstrates none of them.

---

## 8. Summary table

| Change | Type | Measured | Stable? |
|---|---|---|---|
| `idx_txn_type_date` on B4 | Index | **+88.4%** | yes (87.4 / 87.6 / 88.4) |
| `YEAR()` → date range (R1) | Rewrite | **+77.3%** | yes (76.5 / 76.6 / 77.3) |
| `SELECT *` → narrow select (R3) | Rewrite | **+44.5%** | yes (36.6 / 43.3 / 44.5) |
| `idx_cust_name` on B6 | Index | **+39.3%** | yes |
| `idx_txn_acct_type_date` on B3 | Index | **+30.7%** | yes |
| `idx_txn_date` on B2 | Index | **+28.5%** | yes (28.4 / 28.4 / 28.5) |
| `idx_txn_account_date` on B1 | Index | +15.0% | plan change yes, timing noisy |
| `accounts` composites (B5/B5b/B7) | Index | ~0% | no effect at 843 rows |
| `NOT IN` → `NOT EXISTS` (R4) | Rewrite | −2.7% | identical plans; correctness fix only |
| `OR` → `UNION ALL` (R2) | Rewrite | **−21.8%** | rewrite is worse; index merge already good |
| **Median, all eight indexed queries** | | **+25.8%** | 25.8 / 30.0 / 25.8 |
