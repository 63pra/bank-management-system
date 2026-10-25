# Database Design — `bank_db`

MySQL 8.0 · InnoDB · `utf8mb4_0900_ai_ci` · all money columns `DECIMAL(15,2)`

> **Money is never stored as FLOAT or DOUBLE.** Binary floating point cannot represent 0.10 exactly,
> so repeated deposits accumulate error. `DECIMAL(15,2)` is exact base-10 fixed point: max
> 9,999,999,999,999.99, which is more than enough and never drifts. This is a standard interview
> question — the answer is "DECIMAL, because floats lose cents."

---

## 1. Table inventory

| # | Table | Purpose | Rows (seeded) |
|---|---|---|---|
| 1 | `branches` | Physical bank branches | 8 |
| 2 | `account_types` | Product catalogue: savings / current / salary | 3 |
| 3 | `customers` | Account holders | 600 |
| 4 | `employees` | Staff who log in and act on accounts | ~20 |
| 5 | `accounts` | A customer's account at a branch | ~800 |
| 6 | `transfers` | Parent record for a two-legged fund transfer | ~5,000 |
| 7 | `transactions` | Immutable ledger — one row per money movement | ~50,000 |
| 8 | `beneficiaries` | Payees a customer has saved | ~900 |
| 9 | `audit_logs` | Trigger-written trail of sensitive changes | grows |
| 10 | `ref_sequences` | Reference-number counters (MySQL has no `SEQUENCE`) | 2 |

Ten tables. `transfers` is the addition to the brief's suggested list — §4.6 justifies it.
`ref_sequences` was added during Phase 2, not designed up front; §2.10 explains why it turned out
to be unavoidable.

---

## 2. Table specifications

### 2.1 `branches`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `branch_id` | `INT UNSIGNED` | **PK**, AUTO_INCREMENT | surrogate key |
| `branch_code` | `VARCHAR(10)` | NOT NULL, **UNIQUE** | e.g. `BLR001` |
| `branch_name` | `VARCHAR(100)` | NOT NULL | |
| `ifsc_code` | `CHAR(11)` | NOT NULL, **UNIQUE**, `CHECK (ifsc_code REGEXP '^[A-Z]{4}0[A-Z0-9]{6}$')` | real IFSC format |
| `address_line1` | `VARCHAR(150)` | NOT NULL | |
| `city` | `VARCHAR(60)` | NOT NULL | |
| `state` | `VARCHAR(60)` | NOT NULL | |
| `pincode` | `CHAR(6)` | NOT NULL, `CHECK (pincode REGEXP '^[1-9][0-9]{5}$')` | |
| `phone` | `VARCHAR(15)` | NOT NULL | |
| `opened_date` | `DATE` | NOT NULL | |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE | |
| `created_at` | `TIMESTAMP` | NOT NULL DEFAULT `CURRENT_TIMESTAMP` | |
| `updated_at` | `TIMESTAMP` | NOT NULL DEFAULT `CURRENT_TIMESTAMP` ON UPDATE `CURRENT_TIMESTAMP` | |

### 2.2 `account_types`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `account_type_id` | `TINYINT UNSIGNED` | **PK**, AUTO_INCREMENT | |
| `type_code` | `VARCHAR(20)` | NOT NULL, **UNIQUE** | `SAVINGS`, `CURRENT`, `SALARY` |
| `type_name` | `VARCHAR(50)` | NOT NULL | |
| `min_balance` | `DECIMAL(15,2)` | NOT NULL DEFAULT 0.00, `CHECK (min_balance >= 0)` | savings 1000, current 5000, salary 0 |
| `interest_rate` | `DECIMAL(5,4)` | NOT NULL DEFAULT 0.0000, `CHECK (interest_rate BETWEEN 0 AND 0.5)` | 0.0350 = 3.5 % |
| `daily_withdrawal_limit` | `DECIMAL(15,2)` | NOT NULL, `CHECK (daily_withdrawal_limit > 0)` | |
| `description` | `VARCHAR(255)` | NULL | |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE | |
| `created_at` / `updated_at` | `TIMESTAMP` | as above | |

**Why this is a table and not an ENUM on `accounts`:** `min_balance` and `interest_rate` are
*attributes of the product*, not of the account. Storing them per account would repeat the same
value 400 times (an update anomaly — change the savings rate and you must touch every row). This is
the 3NF justification in §5.

### 2.3 `customers`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `customer_id` | `INT UNSIGNED` | **PK**, AUTO_INCREMENT | |
| `customer_code` | `CHAR(10)` | NOT NULL, **UNIQUE** | `CUST000001` — the human-facing id |
| `first_name` | `VARCHAR(60)` | NOT NULL | |
| `last_name` | `VARCHAR(60)` | NOT NULL | |
| `date_of_birth` | `DATE` | NOT NULL, `CHECK (date_of_birth <= '2008-01-01')` | see note below |
| `gender` | `ENUM('MALE','FEMALE','OTHER')` | NULL | |
| `email` | `VARCHAR(120)` | NOT NULL, **UNIQUE**, `CHECK (email LIKE '%_@_%._%')` | |
| `phone` | `VARCHAR(15)` | NOT NULL, **UNIQUE**, `CHECK (phone REGEXP '^[0-9]{10}$')` | |
| `address_line1` | `VARCHAR(150)` | NOT NULL | |
| `address_line2` | `VARCHAR(150)` | NULL | |
| `city` | `VARCHAR(60)` | NOT NULL | |
| `state` | `VARCHAR(60)` | NOT NULL | |
| `pincode` | `CHAR(6)` | NOT NULL | |
| `kyc_status` | `ENUM('PENDING','VERIFIED','REJECTED')` | NOT NULL DEFAULT `'PENDING'` | |
| `kyc_verified_at` | `DATETIME` | NULL | |
| `status` | `ENUM('ACTIVE','INACTIVE','CLOSED')` | NOT NULL DEFAULT `'ACTIVE'` | soft delete lives here |
| `created_at` / `updated_at` | `TIMESTAMP` | as above | `created_at` powers the monthly-acquisition query |

> **Note on the age CHECK.** MySQL `CHECK` constraints must be deterministic, so
> `CHECK (date_of_birth <= CURDATE() - INTERVAL 18 YEAR)` is **rejected** — non-deterministic
> functions are not allowed. The literal cut-off date is the workable database-level guard; the
> exact "18 years old today" rule is enforced in `app/utils/validators.py`. Knowing *why* the
> obvious version fails is worth more in an interview than the constraint itself.
>
> `full_name` is deliberately **not** stored — it is derivable from first + last name, so storing it
> would be a transitive dependency. `CONCAT_WS(' ', first_name, last_name)` in the views instead.
> Age is likewise not stored; it changes every year and would go stale.

### 2.4 `employees`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `employee_id` | `INT UNSIGNED` | **PK**, AUTO_INCREMENT | |
| `employee_code` | `VARCHAR(10)` | NOT NULL, **UNIQUE** | `EMP0001` |
| `branch_id` | `INT UNSIGNED` | NOT NULL, **FK → branches** ON DELETE RESTRICT ON UPDATE CASCADE | |
| `full_name` | `VARCHAR(120)` | NOT NULL | |
| `email` | `VARCHAR(120)` | NOT NULL, **UNIQUE** | login id |
| `password_hash` | `CHAR(60)` | NOT NULL | bcrypt; never selected into a view or API response |
| `role` | `ENUM('TELLER','MANAGER','ADMIN')` | NOT NULL DEFAULT `'TELLER'` | |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE | |
| `last_login_at` | `DATETIME` | NULL | |
| `created_at` / `updated_at` | `TIMESTAMP` | as above | |

### 2.5 `accounts`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `account_id` | `INT UNSIGNED` | **PK**, AUTO_INCREMENT | |
| `account_number` | `CHAR(12)` | NOT NULL, **UNIQUE**, `CHECK (account_number REGEXP '^[0-9]{12}$')` | human-facing |
| `customer_id` | `INT UNSIGNED` | NOT NULL, **FK → customers** ON DELETE RESTRICT ON UPDATE CASCADE | |
| `branch_id` | `INT UNSIGNED` | NOT NULL, **FK → branches** ON DELETE RESTRICT ON UPDATE CASCADE | |
| `account_type_id` | `TINYINT UNSIGNED` | NOT NULL, **FK → account_types** ON DELETE RESTRICT ON UPDATE CASCADE | |
| `balance` | `DECIMAL(15,2)` | NOT NULL DEFAULT 0.00, **`CHECK (balance >= 0)`** | the money guard |
| `status` | `ENUM('ACTIVE','FROZEN','DORMANT','CLOSED')` | NOT NULL DEFAULT `'ACTIVE'` | |
| `opened_date` | `DATE` | NOT NULL | |
| `closed_date` | `DATE` | NULL, `CHECK (closed_date IS NULL OR closed_date >= opened_date)` | |
| `created_at` / `updated_at` | `TIMESTAMP` | as above | |

`CHECK (balance >= 0)` is the last line of defence against an overdraft. Even a hand-written
`UPDATE accounts SET balance = balance - 999999` in a MySQL shell fails.

### 2.6 `transfers`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `transfer_id` | `BIGINT UNSIGNED` | **PK**, AUTO_INCREMENT | |
| `transfer_ref` | `CHAR(18)` | NOT NULL, **UNIQUE** | `TRF20260816000123` |
| `from_account_id` | `INT UNSIGNED` | NOT NULL, **FK → accounts** ON DELETE RESTRICT | |
| `to_account_id` | `INT UNSIGNED` | NOT NULL, **FK → accounts** ON DELETE RESTRICT | |
| `amount` | `DECIMAL(15,2)` | NOT NULL, `CHECK (amount > 0)` | |
| `status` | `ENUM('PENDING','COMPLETED','FAILED','REVERSED')` | NOT NULL DEFAULT `'PENDING'` | |
| `description` | `VARCHAR(255)` | NULL | |
| `initiated_by_employee_id` | `INT UNSIGNED` | NULL, **FK → employees** ON DELETE SET NULL | |
| `initiated_at` | `DATETIME` | NOT NULL DEFAULT `CURRENT_TIMESTAMP` | |
| `completed_at` | `DATETIME` | NULL | |
| — | table-level | **`CHECK (from_account_id <> to_account_id)`** | no self-transfer |

### 2.7 `transactions` — the ledger

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `transaction_id` | `BIGINT UNSIGNED` | **PK**, AUTO_INCREMENT | BIGINT: a ledger outgrows INT |
| `reference_no` | `CHAR(20)` | NOT NULL, **UNIQUE** | `TXN20260816000000123` |
| `account_id` | `INT UNSIGNED` | NOT NULL, **FK → accounts** ON DELETE **RESTRICT** | history can never be orphaned |
| `txn_type` | `ENUM('DEPOSIT','WITHDRAWAL','TRANSFER_IN','TRANSFER_OUT')` | NOT NULL | |
| `amount` | `DECIMAL(15,2)` | NOT NULL, **`CHECK (amount > 0)`** | direction lives in `txn_type`, so amount is always positive |
| `balance_after` | `DECIMAL(15,2)` | NOT NULL, `CHECK (balance_after >= 0)` | running balance snapshot |
| `counterparty_account_id` | `INT UNSIGNED` | NULL, **FK → accounts** ON DELETE SET NULL | the other side of a transfer |
| `transfer_id` | `BIGINT UNSIGNED` | NULL, **FK → transfers** ON DELETE RESTRICT | links the two legs |
| `channel` | `ENUM('BRANCH','ATM','ONLINE','UPI')` | NOT NULL DEFAULT `'BRANCH'` | |
| `status` | `ENUM('SUCCESS','FAILED','REVERSED')` | NOT NULL DEFAULT `'SUCCESS'` | |
| `description` | `VARCHAR(255)` | NULL | |
| `performed_by_employee_id` | `INT UNSIGNED` | NULL, **FK → employees** ON DELETE SET NULL | |
| `txn_date` | `DATETIME` | NOT NULL DEFAULT `CURRENT_TIMESTAMP` | |
| — | table-level | `CHECK (txn_type IN ('TRANSFER_IN','TRANSFER_OUT') OR transfer_id IS NULL)` | only transfers carry a transfer_id |

**Why store `balance_after` when it is derivable?** It is a deliberate, documented denormalisation.
Recomputing a running balance for a statement means a window function over every prior row of that
account; storing the snapshot makes statement rendering an index range scan. Real core-banking
ledgers do exactly this. It is safe because rows are **append-only** — nothing ever updates a
`transactions` row, so the snapshot cannot go stale. This is the honest answer to "your schema isn't
fully normalised": *yes, in one place, for this reason.*

**Why two rows per transfer instead of one?** So that "show me account 41's history" is a single
`WHERE account_id = 41` index scan, rather than `WHERE from_id = 41 OR to_id = 41` — an `OR` across
two columns that forces either an index merge or a full scan. The `transfers` parent keeps the two
legs tied together and auditable.

### 2.8 `beneficiaries`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `beneficiary_id` | `INT UNSIGNED` | **PK**, AUTO_INCREMENT | |
| `customer_id` | `INT UNSIGNED` | NOT NULL, **FK → customers** ON DELETE **CASCADE** | payee list is worthless without its owner |
| `beneficiary_name` | `VARCHAR(120)` | NOT NULL | |
| `beneficiary_account_number` | `VARCHAR(20)` | NOT NULL | may be at another bank |
| `beneficiary_ifsc` | `CHAR(11)` | NOT NULL | |
| `nickname` | `VARCHAR(50)` | NULL | |
| `linked_account_id` | `INT UNSIGNED` | NULL, **FK → accounts** ON DELETE SET NULL | set when the payee is internal |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE | |
| `created_at` / `updated_at` | `TIMESTAMP` | as above | |
| — | table-level | **UNIQUE (`customer_id`, `beneficiary_account_number`)** | no duplicate payees |

### 2.9 `audit_logs`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `audit_id` | `BIGINT UNSIGNED` | **PK**, AUTO_INCREMENT | |
| `table_name` | `VARCHAR(64)` | NOT NULL | |
| `record_id` | `BIGINT UNSIGNED` | NOT NULL | |
| `action` | `ENUM('INSERT','UPDATE','DELETE')` | NOT NULL | |
| `old_values` | `JSON` | NULL | |
| `new_values` | `JSON` | NULL | |
| `changed_by` | `VARCHAR(100)` | NOT NULL DEFAULT `(CURRENT_USER())` | |
| `changed_at` | `DATETIME` | NOT NULL DEFAULT `CURRENT_TIMESTAMP` | |

Written **only by triggers**. No foreign keys, on purpose: an audit row must survive even if the
record it describes is later removed. Adding an FK here would defeat the point of an audit trail.

### 2.10 `ref_sequences` — added in Phase 2

| Column | Type | Constraints |
|---|---|---|
| `seq_name` | `VARCHAR(30)` | **PK** — `'TXN'`, `'TRF'` |
| `current_value` | `BIGINT UNSIGNED` | NOT NULL DEFAULT 0 |

Every ledger row needs a unique `reference_no` generated *inside the same transaction that writes
the row*. Three obvious approaches all fail on MySQL:

- `AUTO_INCREMENT` can't be read before the insert, and the ledger is append-only so it can't be
  patched in afterwards.
- A **generated column** can't reference an `AUTO_INCREMENT` column — MySQL forbids it explicitly.
- A random suffix risks a `UNIQUE` collision, which would roll back an otherwise-valid transfer.

MySQL has no `SEQUENCE` object, so the standard idiom is a counter row:

```sql
UPDATE ref_sequences SET current_value = LAST_INSERT_ID(current_value + 1) WHERE seq_name = 'TXN';
SELECT LAST_INSERT_ID();   -- per-connection, so concurrent callers can't collide
```

The `UPDATE` takes an exclusive row lock held until the caller's `COMMIT`, and `LAST_INSERT_ID()`
is session-scoped. **Trade-off, stated plainly:** every money operation now serialises on one row.
At this scale that is invisible; a real bank would shard the counter per branch or per day, or
accept UUID references and give up human-readable ordering.

---

## 3. Relationship map

| Parent | Child | Cardinality | Meaning |
|---|---|---|---|
| `customers` | `accounts` | 1 : N | one customer, many accounts |
| `branches` | `accounts` | 1 : N | an account is homed at one branch |
| `account_types` | `accounts` | 1 : N | a product has many accounts |
| `branches` | `employees` | 1 : N | staff posted to a branch |
| `accounts` | `transactions` | 1 : N | every ledger row belongs to exactly one account |
| `transfers` | `transactions` | 1 : 2 | one transfer produces a TRANSFER_OUT and a TRANSFER_IN |
| `accounts` | `transfers` (from) | 1 : N | outgoing transfers |
| `accounts` | `transfers` (to) | 1 : N | incoming transfers |
| `customers` | `beneficiaries` | 1 : N | saved payees |
| `accounts` | `beneficiaries` | 1 : N (optional) | `linked_account_id` when the payee is internal |
| `employees` | `transactions` | 1 : N (optional) | who performed it |

**`accounts` ↔ `accounts` is a many-to-many through `transfers`** — a self-referencing relationship
resolved by a junction table that carries its own attributes (amount, status, timestamps).

### Referential-action rationale

| FK | ON DELETE | Why |
|---|---|---|
| `accounts.customer_id` | **RESTRICT** | you may not delete a customer who holds accounts — close them first |
| `accounts.branch_id` | **RESTRICT** | a branch with live accounts cannot vanish |
| `accounts.account_type_id` | **RESTRICT** | deleting a product would strand its accounts |
| `transactions.account_id` | **RESTRICT** | **the ledger is sacred** — CASCADE here would silently erase financial history |
| `transactions.transfer_id` | **RESTRICT** | a transfer's legs must not outlive their parent |
| `transactions.counterparty_account_id` | **SET NULL** | informational only; losing it must not block anything |
| `transactions.performed_by_employee_id` | **SET NULL** | staff leave; their transactions stay |
| `transfers.from/to_account_id` | **RESTRICT** | same reason as the ledger |
| `beneficiaries.customer_id` | **CASCADE** | a payee list has no meaning without its owner |
| `beneficiaries.linked_account_id` | **SET NULL** | the payee record survives as an external one |
| `employees.branch_id` | **RESTRICT** | staff must be reassigned before a branch closes |

**Every FK uses `ON UPDATE RESTRICT`** — and that is not a style preference, it is forced. The
original design used `ON UPDATE CASCADE` everywhere on the reasoning that surrogate keys never
change so a cascade is harmless. MySQL rejected the schema with:

```
ERROR 3823 (HY000): Column 'from_account_id' cannot be used in a check constraint
'chk_transfers_distinct': needed in a foreign key constraint 'fk_transfers_from'
referential action.
```

A column that is the target of a referential **action** (`CASCADE` or `SET NULL`) may not also
appear in a `CHECK` constraint, because the action would rewrite the column behind the constraint's
back. So the choice was: keep `CHECK (from_account_id <> to_account_id)`, or keep the cascade.
The constraint is worth more — surrogate primary keys are immutable by design, which makes
`ON UPDATE CASCADE` dead code anyway. The same fix applied to
`transactions.counterparty_account_id`, which is read by `chk_txn_counterparty`.

**Consequence:** the system has essentially no hard deletes on money-bearing data. "Delete customer"
in the API sets `status = 'CLOSED'`; a genuine `DELETE` is attempted and returns HTTP 409 if
accounts exist, which is itself a referential-integrity test case in Phase 9.

---

## 4. Design decisions worth defending

1. **Surrogate integer PKs everywhere**, with the human-readable identifier (`account_number`,
   `customer_code`, `reference_no`) as a separate `UNIQUE` column. Narrow keys keep every secondary
   index small, and a natural key that turns out to be mutable (a customer's phone number) does not
   cascade through the whole database.
2. **ENUM vs lookup table.** `account_types` is a table because it carries attributes. `status`,
   `txn_type`, `kyc_status`, `role`, `channel` are `ENUM`s because they are fixed, attribute-free
   vocabularies of the application's own logic. The trade-off — changing an ENUM needs a DDL
   `ALTER` — is acceptable for values that change once every few years.
3. **`UNSIGNED` integers** for all ids and counts: doubles the positive range and makes "no negative
   ids" structural.
4. **Append-only ledger.** `transactions` rows are never `UPDATE`d or `DELETE`d. A reversal is a new
   compensating row with `status = 'REVERSED'` on the original's pair. Immutability is what makes
   `balance_after` trustworthy.
5. **`transfers` as a first-class table.** Without it, a transfer is two loosely-coupled ledger rows
   and there is no single record to attach status, retry, or reversal to. With it, the invariant
   "every completed transfer has exactly two SUCCESS legs summing to zero net movement" is one
   `HAVING COUNT(*) = 2` query — a reconciliation check worth showing in an interview.
6. **`utf8mb4`** so Indian names and any Unicode character store correctly.

---

## 5. Normalisation

The schema is in **Third Normal Form (3NF)**, with one documented, justified exception.

**1NF — atomic values, no repeating groups.** Address is split into line1 / line2 / city / state /
pincode rather than one blob. A customer's several accounts are rows in `accounts`, not
`account1`/`account2`/`account3` columns. No column holds a comma-separated list.

**2NF — no partial dependency on part of a composite key.** Every table has a single-column
surrogate primary key, so a partial dependency is structurally impossible. The one place a composite
key was tempting — `beneficiaries` keyed by (`customer_id`, `account_number`) — uses a surrogate PK
with that pair as a `UNIQUE` constraint instead, which enforces the same rule while keeping the FK
narrow.

**3NF — no transitive dependency; every non-key column depends on the key, the whole key, and
nothing but the key.**

Concretely, here is what was *removed* to get there:

| Denormalised temptation | Why it violates 3NF | Where it lives instead |
|---|---|---|
| `accounts.min_balance`, `accounts.interest_rate` | depend on `account_type_id`, not on `account_id` | `account_types` |
| `accounts.branch_name`, `accounts.ifsc_code` | depend on `branch_id` | `branches` |
| `transactions.customer_name` | depends on `account_id` → `customer_id` — a two-hop transitive dependency | joined in, or read from `vw_transaction_summary` |
| `customers.full_name` | derivable from `first_name` + `last_name` | `CONCAT_WS` in views |
| `customers.age` | derivable from `date_of_birth`, and goes stale | `TIMESTAMPDIFF(YEAR, dob, CURDATE())` |
| `branches.total_deposits` | an aggregate of `accounts` — would need updating on every transaction | `SUM()` query / view |

**BCNF.** Every determinant in every table is a candidate key, so the schema also satisfies BCNF.
For example in `accounts`, `account_number` determines every other column, and it is itself a
candidate key (UNIQUE + NOT NULL).

**The one deliberate exception: `transactions.balance_after`.** Strictly, this is derivable from the
account's opening balance plus every prior transaction, so it is redundant. It is kept because
(a) recomputing a running balance for a statement is O(all prior rows) with a window function
against a range scan of a few rows, and (b) the table is append-only, so the value can never become
inconsistent with the history it summarises. Denormalising *knowingly, for a stated performance
reason, in a place where the anomaly risk is structurally zero* is a different thing from failing to
normalise — and saying that sentence in an interview is the point.

---

## 6. Indexing strategy

### 6.1 Principle

Every index makes reads faster and writes slower, and costs disk. So each one below is tied to a
specific query the application actually runs. The measured before/after evidence goes in
`docs/performance_analysis.md` in Phase 8 — created *after* running `EXPLAIN` on the un-indexed
schema, so the numbers are real.

InnoDB detail that drives the design: the PK is the **clustered index** — the table *is* the PK
B-tree — and every secondary index entry stores the PK value as its row pointer. So secondary index
lookups cost a second seek into the clustered index unless the index *covers* the query.

### 6.2 Indexes created automatically

Primary keys (clustered) and every `UNIQUE` constraint: `branch_code`, `ifsc_code`, `type_code`,
`customer_code`, `email`, `phone`, `account_number`, `reference_no`, `transfer_ref`, employee
`email`/`employee_code`, and the `(customer_id, beneficiary_account_number)` pair. MySQL also
auto-creates an index on every foreign-key column, which covers `accounts.customer_id`,
`accounts.branch_id`, `transactions.account_id`, and so on — a fact worth knowing, because it means
some "obvious" indexes are already there and adding them again is pure waste.

### 6.3 Deliberate additional indexes

| Index | Table | Serves |
|---|---|---|
| `idx_txn_account_date (account_id, txn_date DESC)` | `transactions` | **the hot query** — account statement, newest first. Composite, so one index satisfies both the filter and the sort; without it MySQL filters on the FK index then does a `filesort`. |
| `idx_txn_date (txn_date)` | `transactions` | monthly volume / trend analytics that scan a date range across all accounts |
| `idx_txn_type_date (txn_type, txn_date)` | `transactions` | deposit-vs-withdrawal trend; conditional aggregation by type over a period |
| `idx_txn_acct_type_date (account_id, txn_type, txn_date)` | `transactions` | "this account's withdrawals in March" — the filtered-history API path |
| `idx_acct_customer_status (customer_id, status)` | `accounts` | a customer's *active* accounts; replaces the plain FK index |
| `idx_acct_branch_status (branch_id, status)` | `accounts` | active accounts per branch (dashboard + branch report) |
| `idx_acct_type_status (account_type_id, status)` | `accounts` | average balance by product |
| `idx_cust_status_kyc (status, kyc_status)` | `customers` | KYC work-queue and the active-customer percentage |
| `idx_cust_created (created_at)` | `customers` | monthly customer acquisition |
| `idx_cust_name (last_name, first_name)` | `customers` | customer search by name prefix |
| `idx_transfer_from_date (from_account_id, initiated_at)` | `transfers` | outgoing transfer history |
| `idx_audit_table_record (table_name, record_id, changed_at)` | `audit_logs` | "show the history of account 41" |

### 6.4 Column-order rule

A composite index is usable left-to-right only. `(account_id, txn_date)` serves
`WHERE account_id = ?`, and `WHERE account_id = ? AND txn_date > ?`, and the `ORDER BY txn_date`
that follows — but **not** `WHERE txn_date > ?` alone. That is why `idx_txn_date` exists separately.
The general rule applied throughout: **equality columns first, then the range/sort column.**

### 6.5 Indexes deliberately *not* created

- No index on `transactions.amount` — analytics aggregate it, they don't filter on it, and its
  selectivity is poor.
- No index on `accounts.balance` — it is updated on every single transaction, so an index there
  would be rewritten constantly for queries that are all "top N by balance", which sort a small
  table anyway.
- No index on low-cardinality columns alone (`status`, `gender`, `kyc_status`). With three or four
  distinct values across thousands of rows the optimiser will correctly ignore it and scan instead.
  They appear only as the *trailing* part of composite indexes.
- No full-text index — `LIKE 'prefix%'` on `idx_cust_name` is enough at this scale, and it is honest
  to say a real system would need one.

### 6.6 Anti-patterns the queries avoid

- **No function on an indexed column in a `WHERE`.** `WHERE YEAR(txn_date) = 2026` cannot use an
  index; `WHERE txn_date >= '2026-01-01' AND txn_date < '2027-01-01'` can. This "sargable rewrite"
  is one of the query restructurings measured in Phase 8.
- **No leading-wildcard `LIKE '%smith%'`** on indexed search columns.
- **No `SELECT *`** in the analytical queries — narrower selects give the optimiser a chance to use a
  covering index.
- **No `OR` across two different columns** where a `UNION ALL` of two index scans is faster — which
  is precisely why transfers are stored as two ledger rows (§2.7).

---

## 7. Views, procedures, triggers — as built in Phase 2

**Views (5)** — `database/03_views.sql`

| View | Why it exists |
|---|---|
| `vw_customer_account_summary` | The `accounts → customers → branches → account_types` join that the accounts page, customer page, search box and half the analytics all need. Writing it once stops someone dropping a join condition and producing a cartesian product. Also where `full_name` is derived, since it is deliberately not stored. |
| `vw_transaction_summary` | Puts account number and customer name next to each ledger row, and derives `signed_amount` — the ledger stores amounts as always-positive with direction in `txn_type`, so the sign has to be applied somewhere, and doing it once means no caller can get it backwards. |
| `vw_branch_performance` | Backs the reports page. Uses **two derived tables**, not one join: joining `accounts` to `transactions` and then aggregating would multiply each balance by its transaction count — the fan-out bug that silently inflates `SUM()`. |
| `vw_daily_transaction_stats` | Conditional aggregation over one pass of the index: counts and totals per day per type, for the trend chart. |
| `vw_account_balance_check` | **The integrity proof.** Recomputes every balance from the ledger and diffs it against `accounts.balance`. Any non-zero `discrepancy` means a partial write survived. Phase 9 asserts it returns zero rows — that is how "transfers are atomic" is tested rather than claimed. |

None of the views expose `employees.password_hash`; a view is also an access-control surface, and
`verify_schema.py` asserts this.

**Stored procedures (6)** — `database/04_procedures.sql`

`sp_deposit`, `sp_withdraw`, `sp_transfer_funds`, `sp_close_account`,
`sp_customer_account_summary`, and the helper `sp_next_reference`. Each money procedure owns its
own transaction and declares `EXIT HANDLER FOR SQLEXCEPTION → ROLLBACK; RESIGNAL`. Business-rule
failures `SIGNAL SQLSTATE '45000'` with a distinct `MYSQL_ERRNO` in the 5000 range, so Flask maps
them to HTTP codes by number instead of parsing message strings:

| errno | meaning | HTTP |
|---|---|---|
| 5001 | ACCOUNT_NOT_FOUND | 404 |
| 5002 | ACCOUNT_NOT_ACTIVE | 409 |
| 5003 | INVALID_AMOUNT | 400 |
| 5004 | INSUFFICIENT_FUNDS | 409 |
| 5005 | SAME_ACCOUNT | 400 |
| 5006 | DAILY_LIMIT_EXCEEDED | 409 |
| 5007 | ACCOUNT_NOT_EMPTY | 409 |
| 5008 | CUSTOMER_NOT_FOUND | 404 |
| 5100 / 5101 | LEDGER_IMMUTABLE (trigger) | 409 |

`sp_withdraw` enforces two rules a deposit does not: the resulting balance must clear the **account
type's** minimum (savings 1000, current 5000, salary 0 — stricter than the table's
`CHECK (balance >= 0)`, which stays as the backstop), and the day's withdrawals plus this one must
not exceed `daily_withdrawal_limit`.

**Triggers (5)** — `database/05_triggers.sql`. The Phase 1 plan said four; the fifth is justified
below.

| Trigger | Group | What and why |
|---|---|---|
| `trg_transactions_before_update` | immutability | Unconditional `SIGNAL`. |
| `trg_transactions_before_delete` | immutability | Unconditional `SIGNAL`. Together these two make append-only a *guarantee* rather than a convention — which is the entire licence for storing `balance_after`. |
| `trg_accounts_after_update` | audit | Logs balance / status / closed_date changes with before-and-after JSON. |
| `trg_accounts_after_insert` | audit | An account appearing from nowhere is as interesting as a balance change, and the AFTER UPDATE trigger cannot see inserts. |
| `trg_customers_after_update` | audit | **The fifth.** Logs KYC and lifecycle changes only. KYC is the one customer attribute with a regulatory consequence, and "who marked this customer VERIFIED, and when" is the first question an auditor asks. Contact-detail edits are not logged — that is noise, and it is what `updated_at` is for. |

Audit rows record `COALESCE(@app_user, CURRENT_USER())`, so the service layer's
`SET @app_user = 'EMP0007'` attributes the change to a person, and a change made directly in
Workbench still gets attributed to a MySQL account.

The `reference_no`-generating trigger from the Phase 1 plan was dropped: a `BEFORE INSERT` trigger
cannot safely allocate a unique sequential number, which is what forced `ref_sequences` (§2.10).

Explicitly rejected, then and now: **a trigger that updates `accounts.balance` when a transaction
row is inserted.** It is the most common "clever" trigger in student bank projects and it is a
mistake — it hides the money path, defeats `FOR UPDATE` locking (the trigger fires after the lock
decision is already made), and turns a debuggable procedure into action at a distance.

---

## 8. Volumes and reproducibility

Faker with locale `en_IN` and a **fixed random seed (42)** generates the dataset, so
`python scripts/generate_seed.py` produces byte-identical `database/seed.sql` on any machine. Data is
entirely synthetic — no real person's banking information is used.

| Table | Rows |
|---|---|
| branches | 8 |
| account_types | 3 |
| employees | ~20 |
| customers | 600 |
| accounts | ~800 |
| transactions | ~50,000 |
| transfers | ~5,000 |
| beneficiaries | ~900 |

Transactions are spread across 24 months with a realistic weekday/salary-day skew so the monthly
trend queries produce a chart with actual shape rather than noise. 50k rows is the deliberate
choice for Phase 8: below roughly 10k rows MySQL often ignores indexes entirely because a full scan
of a small table is genuinely cheaper — so a smaller dataset would make the optimisation evidence
meaningless.
