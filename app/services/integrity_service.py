"""Reconciliation and audit reads.

Everything the "Integrity & Audit" screen shows. It lives in the service layer
rather than in the UI for the same reason every other query does: routes and
screens are the layer most likely to be copy-pasted and edited, and SQL that
lives there is SQL that eventually gets an f-string in it.

These are read-only. The MySQL application user is granted SELECT, INSERT,
UPDATE and EXECUTE -- not DELETE on transactions and not DROP -- so this screen
could not corrupt anything even if it tried.
"""

from __future__ import annotations

from app.database import db
from app.utils import validators as v


def reconciliation_summary() -> dict:
    """The headline integrity claim, recomputed live.

    vw_account_balance_check re-derives every account's balance from the ledger
    and diffs it against accounts.balance. A non-zero discrepancy anywhere means
    a partial write survived -- which is precisely what sp_transfer_funds's
    EXIT HANDLER and InnoDB's atomicity exist to make impossible. Asserting this
    returns zero rows is how "transfers are atomic" is *tested* rather than
    claimed (docs/database_design.md section 7).
    """
    return db.query_one("""
        SELECT COUNT(*)                                   AS accounts_checked,
               SUM(discrepancy <> 0)                      AS discrepancies,
               COALESCE(SUM(ABS(discrepancy)), 0)         AS total_drift,
               COALESCE(SUM(txn_count), 0)                AS ledger_rows
          FROM vw_account_balance_check
    """)


def discrepancies(limit: int = 50) -> list[dict]:
    limit = min(v.as_int(limit, "limit"), 200)
    return db.query("""
        SELECT account_id, account_number, stored_balance, ledger_balance,
               discrepancy, txn_count
          FROM vw_account_balance_check
         WHERE discrepancy <> 0
         ORDER BY ABS(discrepancy) DESC
         LIMIT %s
    """, (limit,))


def transfer_leg_check(limit: int = 50) -> list[dict]:
    """Every COMPLETED transfer must have exactly two SUCCESS ledger legs whose
    signed amounts cancel. Anything else is a half-applied transfer.

    This is the reconciliation query that justifies `transfers` being a
    first-class table: without a parent row there would be nothing to group by.
    """
    limit = min(v.as_int(limit, "limit"), 200)
    return db.query("""
        SELECT tr.transfer_id, tr.transfer_ref, tr.amount, tr.status,
               COUNT(t.transaction_id) AS leg_count,
               COALESCE(SUM(CASE WHEN t.txn_type = 'TRANSFER_IN'
                                 THEN t.amount ELSE -t.amount END), 0) AS net_movement
          FROM transfers tr
          LEFT JOIN transactions t ON t.transfer_id = tr.transfer_id
                                  AND t.status = 'SUCCESS'
         WHERE tr.status = 'COMPLETED'
         GROUP BY tr.transfer_id, tr.transfer_ref, tr.amount, tr.status
        HAVING leg_count <> 2 OR net_movement <> 0
         ORDER BY tr.transfer_id DESC
         LIMIT %s
    """, (limit,))


def transfer_leg_total() -> int:
    return db.query_one(
        "SELECT COUNT(*) AS n FROM transfers WHERE status = 'COMPLETED'")["n"]


def audit_trail(table_name: str | None = None, record_id=None,
                limit: int = 50) -> list[dict]:
    """Trigger-written trail. `changed_by` is COALESCE(@app_user, CURRENT_USER()),
    so a change made through the app is attributed to an employee code and one
    made directly in Workbench is attributed to a MySQL account -- neither can
    be anonymous."""
    where, params = [], []
    if table_name:
        where.append("table_name = %s")
        params.append(v.as_choice(table_name, {"ACCOUNTS", "CUSTOMERS"},
                                  "table_name").lower())
    if record_id:
        where.append("record_id = %s")
        params.append(v.as_int(record_id, "record_id"))

    clause = f"WHERE {' AND '.join(where)}" if where else ""
    limit = min(v.as_int(limit, "limit"), 500)
    return db.query(f"""
        SELECT audit_id, table_name, record_id, action,
               old_values, new_values, changed_by, changed_at
          FROM audit_logs {clause}
         ORDER BY changed_at DESC, audit_id DESC
         LIMIT %s
    """, params + [limit])


def schema_objects() -> dict:
    """What the database is actually enforcing, counted from the catalogue --
    so the number on screen cannot drift from the schema the way a README can.
    """
    return db.query_one("""
        SELECT
          (SELECT COUNT(*) FROM information_schema.tables
            WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE')  AS tables,
          (SELECT COUNT(*) FROM information_schema.views
            WHERE table_schema = DATABASE())                                AS views,
          (SELECT COUNT(*) FROM information_schema.routines
            WHERE routine_schema = DATABASE() AND routine_type = 'PROCEDURE') AS procedures,
          -- Returns 0 unless the connected MySQL user holds the TRIGGER
          -- privilege on this schema. The application user deliberately does
          -- not: it has SELECT, INSERT, UPDATE and EXECUTE only. A zero here is
          -- least privilege working, not a missing trigger -- the UI says so.
          (SELECT COUNT(*) FROM information_schema.triggers
            WHERE trigger_schema = DATABASE())                              AS triggers,
          -- DISTINCT on the name alone would collapse every table's PRIMARY
          -- into one, and any two tables that happen to share an index name.
          -- The identity of an index is (table, name).
          (SELECT COUNT(DISTINCT CONCAT(table_name, '.', index_name))
             FROM information_schema.statistics
            WHERE table_schema = DATABASE())                                AS indexes_named,
          (SELECT COUNT(*) FROM information_schema.table_constraints
            WHERE constraint_schema = DATABASE()
              AND constraint_type = 'FOREIGN KEY')                          AS foreign_keys,
          (SELECT COUNT(*) FROM information_schema.check_constraints
            WHERE constraint_schema = DATABASE())                           AS check_constraints
    """)
