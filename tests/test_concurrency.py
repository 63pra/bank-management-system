"""Concurrency: the tests that a single-threaded suite cannot fake.

Everything else in this suite runs one statement at a time, so it proves the
rules are enforced but not that they survive two people acting at once. These
tests run real threads against real pooled connections, which is the only way
to exercise SELECT ... FOR UPDATE and the lock-ordering rule in
sp_transfer_funds.
"""

from __future__ import annotations

import threading
from decimal import Decimal

import pytest

from app.database import db
from app.services import transaction_service as txn
from app.utils.errors import AppError


def _run_parallel(fns):
    """Start every callable at the same moment and collect (ok, error) pairs.

    The barrier matters: starting threads in a loop lets the first finish before
    the last begins, and the race never happens.
    """
    results: list[tuple[bool, str | None]] = []
    lock = threading.Lock()
    barrier = threading.Barrier(len(fns))

    def wrapper(fn):
        barrier.wait()
        try:
            fn()
            with lock:
                results.append((True, None))
        except AppError as exc:
            with lock:
                results.append((False, exc.message))
        except Exception as exc:                              # noqa: BLE001
            with lock:
                results.append((False, f"{type(exc).__name__}: {exc}"))

    threads = [threading.Thread(target=wrapper, args=(fn,)) for fn in fns]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def test_concurrent_withdrawals_cannot_overdraw(app, make_customer, make_account,
                                                balance_of, employee):
    """THE LOST-UPDATE TEST.

    Ten threads each try to withdraw 1,000 from an account holding 5,000.
    Without SELECT ... FOR UPDATE, several threads read the same starting
    balance, each computes 5000 - 1000 = 4000, and the account ends at 4,000
    having paid out 10,000. With row locking, exactly five succeed and the
    balance lands on zero.
    """
    with app.app_context():
        acct = make_account(make_customer(), 5000, type_code="SALARY")

        def withdraw():
            with app.app_context():
                txn.withdraw(acct, 1000, "ATM", "concurrent", employee)

        results = _run_parallel([withdraw] * 10)
        succeeded = sum(1 for ok, _ in results if ok)

        assert succeeded == 5, f"expected 5 successes, got {succeeded}: {results}"
        assert balance_of(acct) == Decimal("0.00")

        # And the ledger must agree with the balance.
        paid_out = db.query_one(
            """SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
                WHERE account_id = %s AND txn_type = 'WITHDRAWAL'""",
            (acct,))["total"]
        assert paid_out == Decimal("5000.00")


def test_opposing_transfers_do_not_deadlock(app, make_customer, make_account,
                                            balance_of, employee):
    """THE DEADLOCK TEST.

    A -> B and B -> A running at the same time is the textbook deadlock: one
    holds A waiting for B while the other holds B waiting for A. sp_transfer_funds
    always locks the LOWER account_id first, so the two queue instead of forming
    a cycle.

    If the lock ordering were removed, this test fails with MySQL error 1213
    ("Deadlock found when trying to get lock").
    """
    with app.app_context():
        cust = make_customer()
        a = make_account(cust, 50000, type_code="SALARY")
        b = make_account(cust, 50000, type_code="SALARY")
        total_before = balance_of(a) + balance_of(b)

        def a_to_b():
            with app.app_context():
                for _ in range(10):
                    txn.transfer(a, b, 100, "a->b", employee)

        def b_to_a():
            with app.app_context():
                for _ in range(10):
                    txn.transfer(b, a, 100, "b->a", employee)

        results = _run_parallel([a_to_b, b_to_a])

        failures = [err for ok, err in results if not ok]
        assert not failures, f"deadlock or error under contention: {failures}"

        # 10 each way at the same amount: both balances return to where they started.
        assert balance_of(a) == Decimal("50000.00")
        assert balance_of(b) == Decimal("50000.00")
        assert balance_of(a) + balance_of(b) == total_before


def test_money_is_conserved_under_concurrent_transfers(app, make_customer,
                                                       make_account, balance_of,
                                                       employee):
    """Eight threads move money around a ring of four accounts. Whatever the
    interleaving, the total across all four must not change by a single paisa."""
    with app.app_context():
        cust = make_customer()
        accounts = [make_account(cust, 20000, type_code="SALARY") for _ in range(4)]
        total_before = sum(balance_of(a) for a in accounts)

        def mover(src_i: int, dst_i: int):
            def _go():
                with app.app_context():
                    for _ in range(5):
                        try:
                            txn.transfer(accounts[src_i], accounts[dst_i],
                                         250, "ring", employee)
                        except AppError:
                            pass          # a refused transfer must also leave no trace
            return _go

        pairs = [(0, 1), (1, 2), (2, 3), (3, 0), (0, 2), (2, 0), (1, 3), (3, 1)]
        _run_parallel([mover(s, d) for s, d in pairs])

        assert sum(balance_of(a) for a in accounts) == total_before


def test_reconciliation_still_holds_after_concurrent_load(app):
    """After every concurrent test above, the ledger and the stored balances
    must still agree for EVERY account in the database. This is the single
    assertion that would catch a partial write surviving a race."""
    with app.app_context():
        bad = db.query(
            "SELECT * FROM vw_account_balance_check WHERE discrepancy <> 0")
        assert bad == [], f"balances diverged from the ledger: {bad}"

        orphans = db.query_one("""
            SELECT COUNT(*) n FROM (
                SELECT transfer_id FROM transactions WHERE transfer_id IS NOT NULL
                GROUP BY transfer_id HAVING COUNT(*) <> 2) x""")["n"]
        assert orphans == 0

        pending = db.query_one(
            "SELECT COUNT(*) n FROM transfers WHERE status = 'PENDING'")["n"]
        assert pending == 0
