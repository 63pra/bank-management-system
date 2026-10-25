# Analytics Report — BMS Bank

Twelve business questions, each answered with one SQL query.

Every number below was produced by running `database/analytical_queries.sql`
against the seeded database (600 customers · 843 accounts · 56,390 transactions ·
24 months). Regenerate this table set with:

```bash
python scripts/run_analytics.py            # readable tables
python scripts/run_analytics.py --markdown # the markdown in this file
```

The results cannot drift from the queries, because both come from the same file.

---

## Q1 · Which branches have the highest total deposits?

**SQL features:** view, conditional aggregation, `RANK()`, share-of-total window aggregate.

| branch_code | branch_name | city | active_accounts | total_deposits | net_cash_flow | pct_of_bank_deposits | rank |
|---|---|---|---|---|---|---|---|
| CHE001 | Chennai T Nagar | Chennai | 99 | 128,998,416 | 61,098,625 | 18.59 | 1 |
| MUM001 | Mumbai Fort | Mumbai | 96 | 94,281,888 | 45,895,677 | 13.59 | 2 |
| PUN001 | Pune Koregaon Park | Pune | 102 | 91,621,806 | 44,602,116 | 13.21 | 3 |
| BLR002 | Bengaluru Whitefield | Bengaluru | 124 | 88,720,820 | 46,510,155 | 12.79 | 4 |
| HYD001 | Hyderabad Banjara | Hyderabad | 91 | 84,708,427 | 43,611,717 | 12.21 | 5 |
| BLR001 | Bengaluru MG Road | Bengaluru | 94 | 79,446,564 | 40,332,227 | 11.45 | 6 |
| DEL001 | New Delhi Connaught | New Delhi | 93 | 74,736,206 | 37,174,680 | 10.77 | 7 |
| KOL001 | Kolkata Park Street | Kolkata | 86 | 51,294,953 | 25,395,530 | 7.39 | 8 |

**Interpretation.** Chennai T Nagar takes 18.6% of all deposits from only 99 active
accounts — 11.7% of the account base. Whitefield is the mirror image: the largest branch
by account count (124) sits fourth by deposit value. So the two branches are running
different books, not different volumes of the same book.

**Business insight.** Deposits per account, not account count, is the metric that
separates these branches. Chennai averages roughly ₹13.0 lakh of deposit flow per active
account against Whitefield's ₹7.2 lakh. If branch targets are set on account acquisition,
they are rewarding the wrong behaviour. Kolkata is the genuine underperformer — lowest on
both measures — and is the one that merits a look at local competition rather than a
sales push.

**Caveat worth stating out loud:** every branch is net cash-positive here, which is an
artefact of the simulation (it opens accounts with a funding deposit and never models
account closure outflows). A real bank's ranking would not look this uniform.

---

## Q2 · Which customers generate the highest transaction value?

**SQL features:** CTE, three-table join, `RANK()`, share-of-total window aggregate.

| rank | customer_code | customer_name | txn_count | total_value | avg_txn_value | pct_of_total |
|---|---|---|---|---|---|---|
| 1 | CUST000041 | Samuel Salvi | 3,292 | 96,517,642 | 29,318.85 | 5.77 |
| 2 | CUST000077 | Veda Pai | 1,587 | 46,594,656 | 29,360.21 | 2.79 |
| 3 | CUST000549 | Fitan Date | 1,489 | 43,686,369 | 29,339.40 | 2.61 |
| 4 | CUST000002 | Adya Sangha | 1,044 | 29,883,747 | 28,624.28 | 1.79 |
| 5 | CUST000370 | Amara Dyal | 987 | 29,266,794 | 29,652.27 | 1.75 |
| 6 | CUST000001 | Amrita Bhatti | 844 | 24,966,627 | 29,581.31 | 1.49 |
| 7 | CUST000388 | Kabir Keer | 758 | 22,353,741 | 29,490.42 | 1.34 |
| 8 | CUST000314 | Utkarsh Bhat | 680 | 20,162,830 | 29,651.22 | 1.21 |
| 9 | CUST000216 | Anay Wagle | 692 | 19,931,825 | 28,803.22 | 1.19 |
| 10 | CUST000386 | Qarin Kant | 651 | 18,571,384 | 28,527.47 | 1.11 |

**Interpretation.** The top 10 of 600 customers — 1.7% — account for 21.0% of transaction
value. Note the `avg_txn_value` column: it is nearly identical (₹28.5k–₹29.7k) across all
ten. These customers are not top-ranked because their transactions are larger; they are
top-ranked purely on **frequency**.

**Business insight.** That distinction changes the action. If the top customers were
making large transactions, the product answer would be higher limits or a private-banking
tier. Because they are making *ordinary* transactions very often, the answer is
operational: they are the accounts most exposed to a channel outage, and the ones where a
per-transaction fee would be felt hardest. It also means "transaction value" is a poor
proxy for customer worth here — average balance (Q6) ranks a different set of people.

**Honest note:** the flatness of `avg_txn_value` is partly a property of the generator,
which draws amounts from a uniform range. Real transaction amounts are log-normal, and
the spread across customers would be much wider.

---

## Q3 · What is the monthly transaction trend?

**SQL features:** CTE, conditional aggregation, `AVG() OVER (... ROWS BETWEEN 2 PRECEDING
AND CURRENT ROW)`, `LAG()`.

| month | txn_count | deposits | withdrawals | net_flow | active_accounts | 3mo_avg | mom_growth_pct |
|---|---|---|---|---|---|---|---|
| 2025-08 | 2,362 | 27,966,850 | 14,443,997 | 13,522,853 | 267 | 2,362 | — |
| 2025-09 | 2,558 | 33,379,838 | 15,741,883 | 17,637,955 | 304 | 2,460 | 8.3 |
| 2025-10 | 2,525 | 33,038,247 | 15,519,602 | 17,518,645 | 353 | 2,482 | −1.3 |
| 2025-11 | 2,409 | 30,853,787 | 13,558,353 | 17,295,434 | 397 | 2,497 | −4.6 |
| 2025-12 | 2,597 | 32,859,684 | 16,266,279 | 16,593,405 | 452 | 2,510 | 7.8 |
| 2026-01 | 2,604 | 33,275,072 | 15,082,483 | 18,192,589 | 505 | 2,537 | 0.3 |
| 2026-02 | 2,309 | 30,157,362 | 14,170,920 | 15,986,442 | 560 | 2,503 | −11.3 |
| 2026-03 | 2,539 | 33,978,531 | 15,512,516 | 18,466,015 | 630 | 2,484 | 10.0 |
| 2026-04 | 2,520 | 33,733,113 | 15,169,526 | 18,563,587 | 684 | 2,456 | −0.7 |
| 2026-05 | 2,505 | 31,580,279 | 14,848,803 | 16,731,476 | 713 | 2,521 | −0.6 |
| 2026-06 | 2,491 | 30,214,674 | 14,922,935 | 15,291,739 | 746 | 2,505 | −0.6 |
| 2026-07 | 2,660 | 29,849,077 | 16,460,460 | 13,388,617 | 756 | 2,552 | 6.8 |

**Interpretation.** Transaction count is flat — roughly 2,500 a month all year, and the
3-month moving average never leaves the 2,456–2,552 band. But **active accounts nearly
tripled**, from 267 to 756. Meanwhile net flow *fell* from ₹1.35 crore to ₹1.34 crore via
a peak of ₹1.86 crore, and deposits in July are the lowest of the twelve months.

**Business insight.** This is the most important finding in the report, and it is only
visible because the two series are read together: **transactions per active account
collapsed from 8.8 to 3.5**. The bank is acquiring customers who transact far less than
the existing base. Growth is real in headcount and illusory in activity. The February
−11.3% dip is a short-month artefact, not a signal — a reminder to normalise by working
days before reacting to month-on-month percentages.

The right follow-up is a cohort analysis: split activity by acquisition month and check
whether the 2026 cohorts are genuinely quieter or simply have not ramped up yet.

---

## Q4 · Which account types have the highest average balance?

**SQL features:** `LEFT JOIN` (so a product with no accounts still appears), `GROUP BY`,
share-of-total window aggregate.

| type_code | min_balance | interest_rate | account_count | avg_balance | total_balance | pct_of_accounts |
|---|---|---|---|---|---|---|
| SALARY | 0.00 | 3.00% | 233 | 507,384.36 | 118,220,556 | 27.64 |
| CURRENT | 5,000.00 | 0.00% | 177 | 437,744.39 | 77,480,757 | 21.00 |
| SAVINGS | 1,000.00 | 3.50% | 433 | 343,924.74 | 148,919,414 | 51.36 |

**Interpretation.** The ranking is inverted against the minimum-balance requirement.
Salary accounts have **no** minimum and the **highest** average balance (₹5.07 lakh);
current accounts demand ₹5,000 and hold less. Savings is the volume product — half of all
accounts — but the lowest average balance.

**Business insight.** The minimum-balance rule is not doing the job it exists for.
Salary accounts attract balance because of the recurring inbound credit, not because of a
floor, which suggests the ₹5,000 current-account minimum is a friction with no
corresponding benefit. Also note the interest cost: savings pays 3.5% on ₹14.9 crore
while salary pays 3.0% on ₹11.8 crore — savings is both the largest and the most
expensive pool of funding.

---

## Q5 · What percentage of customers are active?

**SQL features:** conditional aggregation in a single table pass.

| total_customers | active | inactive | closed | pct_active | kyc_verified | pct_kyc_verified | active_and_verified |
|---|---|---|---|---|---|---|---|
| 600 | 558 | 31 | 11 | 93.00 | 487 | 81.17 | 452 |

**Interpretation.** 93% of customers are active, but only 81% have verified KYC — and
only **452 (75.3%) are both**. The gap is 106 customers who are active but not verified.

**Business insight.** That 106 is a concrete work queue, not a statistic. Under this
system's own rules (`account_service.create` refuses to open an account for an unverified
customer) every one of them is blocked from buying another product. It is the single
cheapest revenue unlock in the report: no acquisition spend, just processing.

---

## Q6 · Which customers hold the highest balances?

**SQL features:** view, `DENSE_RANK()`, running cumulative total.

| rank | customer_code | customer_name | account_number | type | current_balance | cumulative_balance |
|---|---|---|---|---|---|---|
| 1 | CUST000041 | Samuel Salvi | 509685464126 | SAVINGS | 9,643,711 | 9,643,711 |
| 2 | CUST000041 | Samuel Salvi | 313545006099 | CURRENT | 7,258,513 | 16,902,224 |
| 3 | CUST000549 | Fitan Date | 463855896682 | SAVINGS | 6,250,155 | 23,152,379 |
| 4 | CUST000077 | Veda Pai | 834046190261 | CURRENT | 5,744,680 | 28,897,059 |
| 5 | CUST000370 | Amara Dyal | 771640267123 | SALARY | 3,694,681 | 32,591,740 |
| 6 | CUST000170 | Meera Prakash | 408528134064 | SALARY | 3,404,154 | 35,995,894 |
| 7 | CUST000388 | Kabir Keer | 125731420582 | SALARY | 3,128,769 | 39,124,663 |
| 8 | CUST000495 | Lila Swamy | 142314134194 | SALARY | 2,823,581 | 41,948,244 |
| 9 | CUST000149 | Indali Sekhon | 498146117496 | SALARY | 2,615,568 | 44,563,812 |
| 10 | CUST000001 | Amrita Bhatti | 688057095874 | SALARY | 2,460,215 | 47,024,027 |

**Interpretation.** The cumulative column is the point of this query. Ten accounts out of
843 hold ₹4.70 crore of the bank's ₹34.46 crore — **13.6% of all deposits in 1.2% of
accounts**. One customer, Samuel Salvi, holds ₹1.69 crore across two accounts (4.9% of
the entire deposit base) and also tops Q2 on transaction value.

**Business insight.** This is a **concentration risk**, which is a different thing from a
sales opportunity. If Samuel Salvi moves his money, the bank loses 5% of its funding in a
day. Any liquidity plan has to treat these ten relationships as named exposures rather
than as part of a statistical pool. The cumulative window is exactly how a treasury team
would present it.

---

## Q7 · Average transaction amount by type, and channel mix

**SQL features:** `GROUP BY ... WITH ROLLUP`, `GROUPING()`, conditional aggregation.

| txn_type | txn_count | total_amount | avg_amount | via_atm | via_online | via_upi | via_branch |
|---|---|---|---|---|---|---|---|
| DEPOSIT | 20,551 | 693,809,080 | 33,760.36 | 188,536,724 | 156,943,480 | 189,385,771 | 158,943,105 |
| WITHDRAWAL | 17,987 | 349,188,353 | 19,413.37 | 102,243,061 | 89,521,908 | 105,882,134 | 51,541,250 |
| TRANSFER_IN | 8,926 | 314,462,902 | 35,229.99 | 0 | 314,462,902 | 0 | 0 |
| TRANSFER_OUT | 8,926 | 314,462,902 | 35,229.99 | 0 | 314,462,902 | 0 | 0 |
| **ALL TYPES** | **56,390** | **1,671,923,237** | **29,649.29** | 290,779,785 | 875,391,192 | 295,267,905 | 210,484,355 |

**Interpretation.** Deposits average ₹33.8k while withdrawals average ₹19.4k — money
arrives in larger, less frequent lumps than it leaves. `TRANSFER_IN` and `TRANSFER_OUT`
match to the rupee on every measure, which is the structural proof that no transfer is
half-recorded. Branch is the weakest withdrawal channel (₹5.15 crore) but a strong deposit
channel (₹15.89 crore).

**Business insight.** Branches are being used to *pay money in* and digital channels to
*take money out*. That is the profile of a network whose main remaining physical job is
cash handling, which is the argument for cash-recycler machines rather than more counter
staff. The ROLLUP row also gives the reconciliation total for free — useful when this
report is checked against the general ledger.

---

## Q8 · Which customers have never made a withdrawal?

**SQL features:** `NOT EXISTS` correlated subquery, `HAVING`.

| customer_code | customer_name | city | accounts | total_balance | customer_since |
|---|---|---|---|---|---|
| CUST000014 | Chandresh Zachariah | Hyderabad | 1 | 400,801 | 2026-04-20 |
| CUST000384 | Mahika Merchant | Kalyan-Dombivli | 2 | 257,363 | 2026-06-22 |
| CUST000154 | Krishna Borah | Sangli-Miraj & Kupwad | 1 | 138,529 | 2026-07-20 |
| CUST000490 | Lavanya Verma | Mahbubnagar | 1 | 136,843 | 2026-07-31 |
| CUST000344 | Omaja Sawhney | Salem | 1 | 104,699 | 2026-06-27 |
| CUST000101 | Saumya Pathak | Hyderabad | 1 | 99,885 | 2026-07-20 |
| CUST000512 | Edhitha Lad | Mumbai | 1 | 65,516 | 2026-07-18 |
| CUST000012 | Unni Bhagat | Jorhat | 1 | 62,213 | 2026-06-16 |
| CUST000306 | Indali Prashad | Kolkata | 1 | 46,358 | 2026-07-27 |
| CUST000226 | Darika Saxena | Pune | 1 | 11,525 | 2026-06-23 |

**Interpretation.** Every customer on this list opened in the last four months. This is
not a "deposit-only, stable funding" segment — it is simply **new customers who have not
started using the account yet**, and the `customer_since` column is what reveals that.

**Business insight.** Reading this as a fixed-deposit campaign list would be a mistake,
and it is the kind of mistake that gets made when a query result is taken at face value.
The correct read is an **onboarding-activation problem**: ₹13.2 lakh is sitting in accounts
that have never been used. The right intervention is activation (set up a mandate, issue a
card, prompt the first payment), not a term-deposit pitch. Adding
`AND a.opened_date < CURDATE() - INTERVAL 6 MONTH` would turn this into the genuinely
dormant-wealth list.

---

## Q9 · Which accounts show unusually high activity?

**SQL features:** two CTEs, `CROSS JOIN` to broadcast a scalar, `STDDEV_POP`, statistical
thresholding at mean + 2σ.

| account_number | customer_name | txn_count | total_value | population_mean | std_devs_above_mean |
|---|---|---|---|---|---|
| 509685464126 | Samuel Salvi | 1,858 | 53,851,371 | 68.4 | 13.26 |
| 834046190261 | Veda Pai | 1,587 | 46,594,656 | 68.4 | 11.26 |
| 463855896682 | Fitan Date | 1,489 | 43,686,369 | 68.4 | 10.53 |
| 313545006099 | Samuel Salvi | 1,434 | 42,666,271 | 68.4 | 10.12 |
| 125731420582 | Kabir Keer | 758 | 22,353,741 | 68.4 | 5.11 |
| 957974871551 | Megha Banerjee | 659 | 18,307,043 | 68.4 | 4.38 |
| 468552046381 | Qarin Kant | 651 | 18,571,384 | 68.4 | 4.32 |

**Interpretation.** The mean account makes 68 transactions; the top account makes 1,858 —
**13.3 standard deviations** above it. Samuel Salvi appears twice, on two different
accounts.

**Business insight.** A "top 10 by transaction count" list would just re-rank the biggest
customers and tell you nothing. Scoring against the population distribution is what turns
it into a triage list, and this is the shape of a real AML monitoring query. The same
customer appearing on multiple accounts is specifically what a structuring pattern looks
like, so it is the first thing a compliance analyst would pull.

**Method caveat worth saying in an interview:** mean + 2σ assumes a roughly normal
distribution, and transaction counts are strongly right-skewed. The extreme outliers drag
the mean and inflate σ, which makes the test *less* sensitive to moderate anomalies. A
production version would use a median/MAD threshold or a log transform. Knowing the
limitation matters more than the query.

---

## Q10 · Monthly customer acquisition

**SQL features:** cumulative `SUM() OVER (ORDER BY ...)`, conditional aggregation.

| month | new_customers | cumulative_customers | kyc_verified | pct_verified |
|---|---|---|---|---|
| 2024-08 | 1 | 1 | 1 | 100.0 |
| 2024-10 | 5 | 8 | 4 | 80.0 |
| 2024-12 | 12 | 26 | 10 | 83.3 |
| 2025-02 | 17 | 62 | 15 | 88.2 |
| 2025-04 | 23 | 101 | 16 | 69.6 |
| 2025-06 | 24 | 150 | 19 | 79.2 |
| 2025-07 | 27 | 177 | 22 | 81.5 |
| … | … | … | … | … |
| 2026-07 | — | 600 | — | — |

**Interpretation.** Acquisition compounds steadily from 1 to 600 over 24 months. The
column that matters is `pct_verified`: it starts near 100% and drops into the 68–85% range
as monthly volume grows past ~20.

**Business insight.** KYC processing is not scaling with acquisition. The verification
rate degrades exactly as intake rises, which is the signature of a manual back-office step
at capacity. Since an unverified customer cannot open an account (Q5), every point of
verification-rate decline is deferred revenue. Read together, Q5 and Q10 turn a vague
"improve onboarding" into a specific one: **add KYC processing capacity, and expect it to
be needed at roughly 20 new customers a month.**

---

## Q11 · Customer segments by balance band

**SQL features:** `CASE`-built segments, pre-aggregated subqueries, share-of-total window.

| segment | customers | avg_balance | segment_balance | avg_transactions | pct_of_deposits |
|---|---|---|---|---|---|
| A. 10L+ | 83 | 2,198,392.72 | 182,466,596 | 382.0 | 52.95 |
| B. 5L–10L | 113 | 703,965.87 | 79,548,143 | 100.5 | 23.08 |
| C. 1L–5L | 281 | 272,810.48 | 76,659,746 | 39.1 | 22.24 |
| D. 10K–1L | 100 | 58,919.64 | 5,891,964 | 19.9 | 1.71 |
| E. under 10K | 23 | 2,359.91 | 54,278 | 15.1 | 0.02 |

**Interpretation.** 83 customers (13.8%) hold 53% of deposits. The bottom two bands — 123
customers, 20.5% of the base — hold 1.7% between them. Transaction frequency tracks
balance almost perfectly: 382 → 100 → 39 → 20 → 15.

**Business insight.** A near-textbook Pareto distribution, and the monotonic relationship
between balance and activity means balance band is a usable proxy for engagement. The
practical conclusion is that servicing cost should be tiered: band E costs the same to
serve as band A and contributes 0.02% of deposits. That is the case for digital-only
servicing at the bottom and named relationship management at the top.

**A bug worth documenting.** The first version of this query joined `customers` →
`accounts` → `transactions` and summed balances in the same pass. The transaction join
multiplied each account row by its transaction count, so `SUM(a.balance)` added the same
balance hundreds of times — it reported an average balance of **₹18.5 crore** against a
true ₹5.7 lakh, a 300× overstatement. The query ran without error and the output looked
plausible. `COUNT(DISTINCT ...)` protects a count from this but does nothing for a `SUM`.
The fix was to aggregate balances and transaction counts at their own grains first, then
join the two summaries. The corrected segment totals now sum to ₹34,46,20,727 — exactly
`SELECT SUM(balance) FROM accounts`, which is the check that proves it.

---

## Q12 · Ledger integrity

**SQL features:** derived tables, `HAVING`, `UNION ALL`.

| integrity_check | failures |
|---|---|
| accounts whose balance disagrees with the ledger | **0** |
| transfers without exactly two ledger legs | **0** |
| transfer legs whose amounts do not cancel | **0** |
| completed transfers still marked PENDING | **0** |

**Interpretation.** Across 843 accounts and 56,390 transactions, every stored balance
equals credits minus debits recomputed from the ledger; all 8,926 transfers have exactly
two legs; and every pair sums to zero net movement.

**Business insight.** This is the query that converts a design claim into evidence. "My
transfers are ACID" is an assertion; four zeros over 56,390 rows is a measurement. It is
also a genuine operational control — a real bank runs exactly this kind of reconciliation
nightly, and a non-zero result is an incident. `tests/test_constraints.py` asserts these
same four counts, so a change that breaks atomicity fails the build rather than quietly
corrupting the book.

---

## What these twelve queries are meant to show

| Capability | Where |
|---|---|
| Joins across 3–4 tables without fan-out errors | Q1, Q2, Q11 |
| CTEs for readable multi-step logic | Q2, Q3, Q9 |
| Window functions — `RANK`, `DENSE_RANK`, `LAG`, moving average, running total, share-of-total | Q1, Q2, Q3, Q6, Q10 |
| Explicit window frames (`ROWS BETWEEN`) and knowing the default is different | Q3 |
| Conditional aggregation instead of multiple queries | Q3, Q5, Q7 |
| `GROUP BY ... WITH ROLLUP` and `GROUPING()` | Q7 |
| `NOT EXISTS` over `NOT IN`, and why | Q8 |
| Statistical methods and their assumptions | Q9 |
| Segmentation with `CASE` | Q11 |
| Data-integrity verification as a first-class query | Q12 |
| Reading two series together to find what neither shows alone | Q3, Q10 |
| Recognising when a result is an artefact rather than a finding | Q1, Q2, Q8 |
