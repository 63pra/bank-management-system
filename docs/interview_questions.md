# Interview Preparation

35 questions with answers grounded in **this** project, plus a two-minute pitch.

Answering from the project beats answering from a textbook. When you can say
"in my schema I did X because Y, and I measured Z", the conversation stops being
a quiz and becomes a discussion between engineers.

---

## The two-minute project explanation

> I built a bank management system in MySQL and Flask, but the honest framing is
> that it's a database project with a web front end, not a web project with a
> database.
>
> The core idea is that every rule protecting money is enforced in the database
> rather than only in the application. Balances can't go negative, transaction
> amounts must be positive, you can't transfer to the same account, and you can't
> delete a customer who holds accounts — those are `CHECK` constraints and foreign
> keys, so they hold even if someone bypasses my API and runs SQL directly in
> Workbench. Python still validates everything, but that's to produce a readable
> error message. The database is what gives the guarantee.
>
> The piece I'd point at first is the transfer. It's a stored procedure that
> writes five rows — a parent transfer record, two balance updates, and two
> ledger legs — inside one InnoDB transaction, with an exit handler that rolls
> everything back on any error. It locks both accounts with `SELECT ... FOR
> UPDATE` in ascending account-ID order, so two transfers in opposite directions
> queue instead of deadlocking. I verified that empirically: I removed the lock
> ordering and re-ran my concurrency test, and MySQL threw error 1213, deadlock
> found. With the ordering it completes cleanly.
>
> I also made the ledger append-only using triggers that reject any UPDATE or
> DELETE on the transactions table. That matters because I store a running
> balance snapshot on each row, which is technically a denormalisation — it's
> only safe because rows can never change after they're written.
>
> To prove it all works I have a view that recomputes every account's balance
> from its transaction history and diffs it against the stored balance. Across
> 843 accounts and 56,000 transactions it returns zero discrepancies, and my test
> suite asserts that after running concurrent transfers from multiple threads.
>
> On the analytics side there are twelve business questions answered in SQL —
> window functions, CTEs, `ROLLUP`, a statistical outlier query. The most
> interesting finding was that transaction count stayed flat at about 2,500 a
> month while active accounts tripled, which means transactions per account fell
> from 8.8 to 3.5. Neither series shows that on its own.
>
> And I benchmarked the indexing properly — warm caches, 51 samples per query,
> three full repeats. Median improvement was about 26%. Two of my changes made
> things worse and I kept them in the report, because a benchmark that only
> reports wins isn't a benchmark.

*(Roughly 2 minutes at a normal pace. If they only give you 30 seconds, use the
first two paragraphs.)*

---

## Database design

**1. Walk me through your schema.**

Ten tables. `customers` and `branches` are the anchors; `accounts` sits between
them and points at `account_types`, which is the product catalogue.
`transactions` is the ledger, one row per money movement, always attached to
exactly one account. `transfers` is a parent record tying together the two ledger
legs of a transfer. Then `employees` for staff logins, `beneficiaries` for saved
payees, `audit_logs` for the trigger-written trail, and `ref_sequences` for
reference-number generation.

**2. Why is `account_types` a table and not an `ENUM` on `accounts`?**

Because it carries attributes. Minimum balance and interest rate are properties
of the *product*, not of an individual account. If I stored them per account I'd
repeat the same value 400 times, and changing the savings rate would mean
updating every row — that's an update anomaly, a 3NF violation. Status and
transaction type *are* `ENUM`s, because they're fixed, attribute-free
vocabularies.

**3. Why store a transfer as two ledger rows instead of one?**

So that "show me this account's history" is a single indexed
`WHERE account_id = 41`. If a transfer were one row with a from and a to column,
that query becomes `WHERE from_id = 41 OR to_id = 41` — an OR across two columns,
which forces an index merge or a full scan. The `transfers` parent keeps the two
legs tied together for status and reconciliation.

Interestingly, when I benchmarked that OR-versus-UNION rewrite on the `transfers`
table, MySQL's index merge actually beat my manual `UNION ALL` by 22%. So the
reasoning holds for the 56,000-row ledger but I couldn't demonstrate it at 8,900
rows. I put that in the report rather than quietly dropping it.

**4. Your `transactions` table stores `balance_after`. Isn't that redundant?**

Yes, and deliberately. It's derivable from the opening balance plus every prior
transaction, so strictly it breaks 3NF. I keep it because rendering a statement
would otherwise need a window function over every prior row of that account,
whereas the snapshot makes it an index range scan.

It's safe because the table is append-only — enforced by triggers, not by
convention — so the value can never disagree with the history it summarises.
Denormalising knowingly, for a stated reason, where the anomaly risk is
structurally zero is a different thing from failing to normalise.

**5. Why `DECIMAL` and not `FLOAT` for money?**

Binary floating point can't represent 0.10 exactly. Deposit ten paise ten times
into a `FLOAT` column and you don't get exactly one rupee. `DECIMAL(15,2)` is
exact base-10 fixed point. I have a test that deposits `0.10` ten times and
asserts the balance is exactly `1001.00` — it would fail on a float column.

**6. Explain your normalisation.**

3NF, and BCNF as well since every determinant is a candidate key. Concretely,
here's what I *removed* to get there: `min_balance` and `interest_rate` off
`accounts` (they depend on the type, not the account), `branch_name` off
`accounts` (depends on branch), `customer_name` off `transactions` (a two-hop
transitive dependency), and `full_name` and `age` off `customers` — both
derivable, and age goes stale.

One documented exception: `balance_after`, for the reason in question 4.

**7. What's the difference between 3NF and BCNF, and does it matter here?**

3NF allows a non-key attribute to determine part of a candidate key in some edge
cases; BCNF forbids any determinant that isn't a candidate key. It doesn't bite
in my schema because every table has a single-column surrogate key and the only
other determinants — `account_number`, `customer_code`, `email` — are themselves
`UNIQUE NOT NULL`, so they're candidate keys too.

**8. Surrogate keys or natural keys?**

Surrogate integers as primary keys, with the human-readable identifier as a
separate `UNIQUE` column. Two reasons: narrow keys keep every secondary index
small, because in InnoDB each secondary index entry stores the primary key as its
row pointer. And a natural key that turns out to be mutable — someone's phone
number — would cascade through the whole database.

**9. Why did you add `ref_sequences`? That looks like a workaround.**

It is one, and it's forced. Every ledger row needs a unique reference number
generated inside the same transaction that writes the row. `AUTO_INCREMENT` can't
be read before the insert, and the ledger is append-only so I can't patch it in
afterwards. A generated column can't reference an `AUTO_INCREMENT` column — MySQL
forbids that explicitly. A random suffix risks a `UNIQUE` collision that would
roll back a valid transfer. MySQL has no `SEQUENCE` object, so the standard idiom
is a counter row updated with `LAST_INSERT_ID(current_value + 1)`, which takes a
row lock and returns the value per-connection.

The cost is that every money operation serialises on one row. At this scale
that's invisible; a real bank would shard the counter per branch or per day.

---

## Keys, constraints and referential integrity

**10. Primary key vs unique key?**

A primary key is one per table, implicitly `NOT NULL`, and in InnoDB it's the
clustered index — the table physically *is* the primary key B-tree. A unique key
can be several per table and can permit NULLs. In my schema `account_id` is the
PK and `account_number` is `UNIQUE` — same uniqueness guarantee, very different
storage role.

**11. What `ON DELETE` behaviour did you choose, and why?**

`RESTRICT` on everything money-bearing. `transactions.account_id` is `RESTRICT`
because `CASCADE` there would silently erase financial history the first time
someone deleted an account. `accounts.customer_id` and `accounts.branch_id` are
`RESTRICT` too.

`CASCADE` appears exactly once, on `beneficiaries.customer_id` — a saved-payee
list holds no money history and is meaningless without its owner.
`SET NULL` on `performed_by_employee_id`, because staff leave and their
transactions stay.

**12. So how do you delete a customer?**

Mostly you don't — the API soft-closes by setting status. But the `DELETE`
endpoint genuinely issues a `DELETE`. If the customer holds accounts, MySQL
raises error 1451 and my data layer maps that to a 409. I deliberately didn't put
a Python `if` in front of it: I wanted the referential-integrity constraint to be
the thing protecting the data, not a check a future refactor could remove.

**13. You used `ON UPDATE RESTRICT` everywhere. Why not `CASCADE`?**

I started with `CASCADE` and MySQL rejected the schema — error 3823. A column
that's the target of a referential *action* can't also appear in a `CHECK`
constraint, because the action would rewrite the column behind the constraint's
back. So I had to choose between cascading and
`CHECK (from_account_id <> to_account_id)`. The constraint is worth more, and
since surrogate keys never change, `ON UPDATE CASCADE` was dead code anyway.

**14. What `CHECK` constraints do you have, and what's the MySQL gotcha?**

24 of them — positive amounts, non-negative balances, IFSC and pincode regexes,
distinct transfer accounts, closed accounts needing a closing date.

The gotcha: `CHECK` expressions must be deterministic, so
`CHECK (date_of_birth <= CURDATE() - INTERVAL 18 YEAR)` is *rejected* — `CURDATE()`
isn't deterministic. I use a literal cut-off date at the database level and
enforce the real "18 years old today" rule in the validator. Also worth knowing:
MySQL 5.7 parses `CHECK` and silently ignores it. It only actually works from 8.0.

---

## Transactions and ACID

**15. What is ACID?**

Atomicity — all of a transaction's writes happen or none do. Consistency — the
database moves from one valid state to another, constraints hold at commit.
Isolation — concurrent transactions don't see each other's partial work.
Durability — once committed, it survives a crash.

**16. How does your transfer guarantee atomicity?**

Five writes inside one InnoDB transaction: the `transfers` parent row, two
balance updates, two ledger inserts, then the status update to `COMPLETED`. The
procedure declares `DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK;
RESIGNAL; END`. `EXIT` means any SQL error at all — a failed `CHECK`, a foreign
key violation, a deadlock — abandons the procedure, undoes every write, and
re-raises the original error unchanged.

My test asserts this concretely: attempt a transfer that will fail on
insufficient funds *after* the parent row has been inserted and the source
debited, then check that both balances are unchanged, no `transfers` row was
added, and no orphan ledger leg exists.

**17. Why does the procedure own the transaction rather than Python?**

I originally had Python open it. That's actively wrong: `START TRANSACTION`
inside a procedure that was itself called from an open transaction *implicitly
commits the outer one*. So nesting them doesn't just duplicate work, it silently
destroys the atomicity it's supposed to provide. One boundary, in one place.

**18. How do you prevent two concurrent withdrawals from overdrawing an account?**

`SELECT ... FOR UPDATE` takes an exclusive row lock, so the second withdrawal
blocks until the first commits and then reads the updated balance. Without it,
both read the same starting balance and both compute a valid-looking result —
the lost update problem.

I have a test that fires ten threads each withdrawing 1,000 from an account
holding 5,000. Exactly five succeed and the balance lands on zero. Without row
locking it would pay out more than the account held.

**19. How do you avoid deadlocks?**

By always acquiring locks in the same global order — ascending `account_id`. If
A→B locks A then B while B→A locks B then A, you get a cycle and InnoDB kills one
with error 1213. Locking the lower ID first means they queue instead.

I verified the test isn't vacuous: I removed the ordering, re-ran the concurrency
test, and got error 1213. Put it back and the same load completes cleanly.

**20. Which isolation level, and why?**

InnoDB's default, `REPEATABLE READ`. I use pessimistic locking rather than an
optimistic read-then-compare because the critical section is microseconds long
and a lost update here means lost money.

Worth knowing: `READ COMMITTED` allows non-repeatable reads, `REPEATABLE READ`
prevents them via MVCC snapshots, and `SERIALIZABLE` prevents phantoms at a real
throughput cost. `FOR UPDATE` reads bypass the MVCC snapshot and read the latest
committed row, which is exactly what a balance check needs.

---

## SQL

**21. Difference between `WHERE` and `HAVING`?**

`WHERE` filters rows before grouping; `HAVING` filters groups after aggregation.
You can't reference an aggregate in `WHERE` because it doesn't exist yet. In my
"customers who never withdrew" query I use `WHERE` for the status filter and
`HAVING total_balance > 0` for the aggregate.

**22. `RANK`, `DENSE_RANK`, `ROW_NUMBER`?**

`ROW_NUMBER` always gives 1,2,3 and breaks ties arbitrarily. `RANK` gives ties the
same position and then skips (1,1,3). `DENSE_RANK` gives ties the same position
without skipping (1,1,2).

I use `RANK` for top customers by transaction value — two customers with the same
total should share a position, and `ROW_NUMBER` would imply a difference that
isn't in the data. I use `DENSE_RANK` for the balance league table where I want
no gaps.

**23. What's a CTE and when is it better than a subquery?**

A named temporary result set defined with `WITH`. Better when the same
intermediate is referenced more than once, when nesting would become unreadable,
or when you need recursion. My outlier query uses two CTEs — one computing
per-account activity, one computing the population mean and standard deviation —
then cross-joins them. As a nested subquery that would be unreadable.

**24. Explain window functions with an example from your project.**

A window function computes across a set of rows related to the current row
without collapsing them, unlike `GROUP BY`. My monthly trend query uses
`AVG(txn_count) OVER (ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)`
for a 3-month moving average.

The frame clause is the part people get wrong: the *default* frame is
`RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW`, which gives a cumulative
average, not a 3-month one. Omitting `ROWS BETWEEN 2 PRECEDING` silently returns
the wrong number.

**25. `NOT IN` versus `NOT EXISTS`?**

Use `NOT EXISTS`. If the subquery returns even one NULL, `NOT IN` evaluates to
UNKNOWN for every row and the query silently returns zero rows. It's one of the
nastiest bugs in SQL because it fails quietly rather than erroring.

But — and I measured this — on MySQL 8 there's *no performance difference*. The
optimiser rewrites `NOT IN` into the same anti-semijoin; my benchmark shows
byte-identical execution plans. So it's a correctness fix, not a speed one, and
saying "NOT EXISTS is faster" would be repeating folklore my own data disproves.

**26. What's a fan-out error?**

Joining a one-to-many relationship and then aggregating the "one" side, so its
values get multiplied by the row count on the "many" side.

I hit this for real. My customer-segmentation query joined `customers` →
`accounts` → `transactions` and summed balances in the same pass. Each account's
balance got added once per transaction. It reported an average customer balance
of ₹18.5 crore against a true ₹5.7 lakh — a 300× overstatement, from a query that
ran without error and returned plausible-looking rows.

`COUNT(DISTINCT ...)` protects a count but does nothing for a `SUM`. The fix is
to aggregate each measure at its own grain first, then join the summaries. I
verified it by checking the segment totals now sum exactly to
`SELECT SUM(balance) FROM accounts`.

**27. Types of JOIN?**

`INNER` keeps matches only. `LEFT` keeps all left rows, NULLs on the right.
`RIGHT` is the mirror. `FULL OUTER` keeps both — MySQL doesn't support it, you
emulate with `LEFT UNION RIGHT`. `CROSS` is the Cartesian product.

`CROSS JOIN` sounds useless until you need it: in my outlier query I cross-join
each account against a one-row stats CTE, which is how you attach a scalar to
every row without a correlated subquery that re-runs per row.

**28. What does `GROUP BY ... WITH ROLLUP` do?**

Adds super-aggregate rows — a grand total — without a second query and a `UNION`.
`GROUPING()` tells you whether a NULL in a column is a real value or a
ROLLUP-generated total. I use it in the transaction-type summary so the report
gets its reconciliation total for free.

---

## Indexing and query optimisation

**29. How does an index work, and what's special about InnoDB?**

A B+ tree that keeps keys sorted so lookups are logarithmic rather than a scan.
In InnoDB the primary key is the *clustered* index — the table is the PK B-tree —
and every secondary index entry stores the PK value as its row pointer. So a
secondary lookup costs a second seek into the clustered index unless the index
covers every column the query needs.

**30. How do you decide the column order in a composite index?**

Equality columns first, then the range or sort column. A composite index is
usable left-to-right only: `(account_id, txn_date)` serves
`WHERE account_id = ?`, and `WHERE account_id = ? AND txn_date > ?`, and the
`ORDER BY txn_date` that follows — but **not** `WHERE txn_date > ?` alone. That's
why I have a separate index on `txn_date`.

**31. Walk me through one optimisation you measured.**

The best one was a deposit-versus-withdrawal aggregation. Before: `EXPLAIN`
showed `type=ALL`, no key, 56,390 rows examined, plus a temporary table. No index
led with `txn_type`, so MySQL had no way in. I added
`idx_txn_type_date (txn_type, txn_date)` — equality column first, range second.
After: `type=range`, using the index, 1,699 rows examined, temporary table gone.
88.4% faster, and stable across three runs.

The general lesson is in the numbers: rows examined dropped 33×. The improvement
came from *not reading rows*, not from reading them faster.

**32. What's sargability?**

Whether a predicate can use an index. `WHERE YEAR(txn_date) = 2026` can't — the
index stores `txn_date`, not `YEAR(txn_date)`, so the optimiser evaluates the
function once per row. Rewriting it as
`txn_date >= '2026-01-01' AND txn_date < '2027-01-01'` made that query **77.3%
faster** in my benchmark: `type=ALL` over 56,390 rows became `type=range` over
2,491.

That's the single most valuable thing in my performance doc, because the slow
version is the one most people write first, it returns correct results, and
nothing warns you.

**33. When is an index NOT worth adding?**

When the table is small — my composite indexes on `accounts` (843 rows) produced
no measurable improvement at all, because a full scan of a small table is
genuinely cheaper than index lookups plus clustered-index seeks. When the column
has low cardinality on its own. When the column is written on every transaction,
like `accounts.balance`, so the index churns constantly. And when it duplicates
an existing index's leftmost prefix.

That last one has a nice detail: when I created composites leading with a foreign
key column, InnoDB *silently dropped* the auto-created FK index and adopted mine.
My explicit `DROP INDEX` statements then failed with error 1091 because the index
was already gone.

**34. How did you benchmark, and how do you know the numbers are real?**

Two identical databases built from the same seed, differing only in whether
`02_indexes.sql` was applied. Ten warm-up runs discarded — otherwise I'd be
comparing a cold buffer pool against a warm one and manufacturing an improvement
out of caching. 51 timed runs, median reported because one scheduler hiccup
wrecks a mean at millisecond scale. `EXPLAIN` captured both times so I can show
*why*. Query rewrites measured separately at a fixed index state so a rewrite and
an index can't take credit for each other.

And I ran the whole suite three times — which mattered. My first run reported one
query as 87% *slower*. Repeating it gave −1.4% and +8.7%. It was noise on a 1.1ms
query, and had I written up that first number my report would contain a
confident, completely false claim.

**35. What does `EXPLAIN` tell you, and what do you look for first?**

Access type first: `const` and `eq_ref` are ideal, `ref` and `range` are good,
`index` is a full index scan, `ALL` is a full table scan. Then `key` — is it
using the index I expect? Then `rows` — the estimate of rows examined. Then
`Extra`: `Using filesort` means a sort the index couldn't satisfy,
`Using temporary` means a temp table, `Using index` means a covering index and is
what you want, `Using index condition` means index condition pushdown.

For my statement query the timing improvement was noisy but `Using filesort`
disappeared from the plan in every single run — the plan change is the reliable
evidence, not the millisecond figure.

---

## Stored procedures, triggers and views

**36. When should logic live in a stored procedure?**

When a sequence of writes must not be observable half-done, and when more than
one client might perform it. My money operations are procedures so the
validate-lock-update-append sequence is the *only* sequence available — a batch
job or a DBA can't do half of it. It also keeps the lock window to one network
round trip instead of three.

Reporting and CRUD stay in the application, where they're easier to version,
test and read.

**37. What triggers do you have, and what did you deliberately not do?**

Five. Two make the ledger append-only by rejecting any UPDATE or DELETE on
`transactions`. Three write audit rows — account balance and status changes,
account creation, and customer KYC or lifecycle changes with before-and-after
JSON.

What I deliberately *didn't* write is the most common trigger in student bank
projects: one that updates `accounts.balance` when a transaction is inserted. It
hides the money path, it's untestable, and it defeats `FOR UPDATE` locking
because the trigger fires after the lock decision is already made. The procedure
updates the balance explicitly, in the open.

**38. Why triggers for audit rather than application code?**

Because an audit trail written by the application can be bypassed by not using
the application. The trigger fires regardless of who's connected. My audit rows
record `COALESCE(@app_user, CURRENT_USER())`, so the service layer attributes the
change to an employee code, and a change made directly in Workbench still gets
attributed to a MySQL account.

**39. What's a view for, and what's the catch?**

Encapsulating a join that several callers would otherwise repeat and get subtly
wrong. My `vw_transaction_summary` flattens a four-table join and derives a
signed amount, so no caller can get the sign backwards.

The catch is that `SELECT *` from a wide view is expensive — I measured it at 44%
slower than selecting six columns from the base table, because the view executes
all its joins to produce columns nothing reads. The view isn't the problem;
`SELECT *` from it is.

A view is also an access-control surface: none of mine expose
`employees.password_hash`, and I have a test asserting that.

---

## API design and security

**40. How do you prevent SQL injection?**

Every statement is parameterised — the driver sends SQL and values separately, so
a value can never be parsed as SQL. All cursor creation is concentrated in one
module, `app/database/db.py`, which makes "everything is parameterised" a
property you can verify by reading one file.

The one exception is `ORDER BY`, because identifiers can't be bound as
placeholders. There I check the client's word against a hard-coded dictionary and
interpolate the *matched constant* — never the client's own string. My test suite
throws eight injection payloads at four entry points and asserts both that the
request is rejected and that the targeted table still exists.

**41. How are passwords stored?**

bcrypt at cost 12. Not SHA-256 — a general-purpose hash is designed to be fast,
which is exactly wrong for passwords because it lets an attacker with the hash
file try billions of guesses per second. bcrypt is deliberately slow and its cost
factor can be raised as hardware improves. The salt is random per password and
stored inside the hash string, so two employees with the same password get
different hashes.

**42. Anything subtle in your login flow?**

Two things. An unknown email still runs a bcrypt comparison against a dummy hash,
so response time doesn't reveal whether an address exists. And "no such user" and
"wrong password" return the identical message — distinguishing them hands an
attacker a list of valid accounts. I have a test asserting the two messages are
byte-identical.

**43. How do you choose HTTP status codes?**

400 for a malformed request, 401 not authenticated, 403 authenticated but not
permitted, 404 unknown resource, 409 for a well-formed request the business rules
forbid — insufficient funds, frozen account, duplicate email. 500 only for
genuine faults, and the client gets a generic message while the traceback goes to
the log. Error text leaks table names, column names and query shapes.

The database's own rule violations get mapped by `MYSQL_ERRNO`, not by parsing
message strings, so rewording a message never breaks the API.

**44. What's your authorization model?**

Three roles. TELLER can move money — that's the job. MANAGER adds KYC changes and
account closure. ADMIN adds customer deletion. It's applied per route with a
decorator rather than a blanket `before_request` hook, so every protected
endpoint is visibly protected in its own source line — a global hook makes it far
too easy to add an endpoint and not notice it's exposed.

Below that, the MySQL user itself is least-privilege: no `DELETE` on `accounts`
or `transactions`, no `DROP`, no `GRANT`. The application cannot destroy
financial history even if it's compromised.

---

## Questions about your process

**45. What was the hardest bug?**

The fan-out in my segmentation query — question 26. It was hard because nothing
failed. No error, plausible-looking rows, and it only surfaced because the
average balance was absurd enough to notice. That taught me to sanity-check
aggregates against a known total, which is why the corrected version is verified
against `SELECT SUM(balance) FROM accounts`.

The most *interesting* one was the connection pool. The reports page fires eight
parallel fetches and my pool held five connections; `mysql-connector` raises
`PoolError` immediately rather than queueing, so two panels randomly 500'd. The
fix wasn't just raising the pool size — that only moves the cliff — it was making
callers wait briefly for a free connection, which is what most pool
implementations do by default.

**46. What would you do differently?**

Partition `transactions` by month before it grows, so old data can be archived
without touching the hot range. Move the reference counter off a single row.
Cache the analytics endpoints, since they aggregate the whole table on every
dashboard load. And I'd write the reconciliation view *first* next time — having
a single query that proves the whole system is consistent made every subsequent
change safe to make.

**47. What are the limitations?**

Single node, no replication or failover. Sessions are plain server-side cookies —
no MFA, no login rate limiting. No interest accrual, statements, or regulatory
reporting. And my synthetic data is smoother than reality: transaction amounts
are uniform where real ones are log-normal, and no account is ever closed with an
outflow. I've noted that in the analytics report wherever it affects a
conclusion, because a finding that's really an artefact of the generator is worse
than no finding.
