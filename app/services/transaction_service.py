"""Money movement.

Every function here is a thin, deliberate wrapper over a stored procedure. That
is the whole design: the validate-lock-update-append sequence lives in the
database (database/04_procedures.sql), so it cannot be half-performed by any
caller, including this one. What this layer adds is input validation with
readable messages, and translation of the procedure's output into API shapes.
"""

from __future__ import annotations

from decimal import Decimal

from app.database import db
from app.utils import validators as v
from app.utils.errors import NotFoundError, ValidationError

CHANNELS = {"BRANCH", "ATM", "ONLINE", "UPI"}
TXN_TYPES = {"DEPOSIT", "WITHDRAWAL", "TRANSFER_IN", "TRANSFER_OUT"}


def deposit(account_id: int, amount, channel: str = "BRANCH",
            description: str | None = None, employee=None) -> dict:
    account_id = v.as_int(account_id, "account_id")
    amount = v.as_amount(amount)
    channel = v.as_choice(channel or "BRANCH", CHANNELS, "channel")

    out, _ = db.call_proc(
        "sp_deposit",
        (account_id, amount, channel, description,
         employee["employee_id"] if employee else None, "", Decimal("0")),
        actor=employee["employee_code"] if employee else None,
    )
    return {
        "reference_no": out[5],
        "account_id": account_id,
        "txn_type": "DEPOSIT",
        "amount": amount,
        "balance_after": out[6],
    }


def withdraw(account_id: int, amount, channel: str = "BRANCH",
             description: str | None = None, employee=None) -> dict:
    account_id = v.as_int(account_id, "account_id")
    amount = v.as_amount(amount)
    channel = v.as_choice(channel or "BRANCH", CHANNELS, "channel")

    out, _ = db.call_proc(
        "sp_withdraw",
        (account_id, amount, channel, description,
         employee["employee_id"] if employee else None, "", Decimal("0")),
        actor=employee["employee_code"] if employee else None,
    )
    return {
        "reference_no": out[5],
        "account_id": account_id,
        "txn_type": "WITHDRAWAL",
        "amount": amount,
        "balance_after": out[6],
    }


def transfer(from_account_id: int, to_account_id: int, amount,
             description: str | None = None, employee=None) -> dict:
    """Atomic transfer. See docs/architecture.md §4 for why nothing partial can
    survive: five writes, one InnoDB transaction, an EXIT HANDLER that rolls
    back on any error, row locks taken in ascending account_id order."""
    from_account_id = v.as_int(from_account_id, "from_account_id")
    to_account_id = v.as_int(to_account_id, "to_account_id")
    amount = v.as_amount(amount)

    if from_account_id == to_account_id:
        raise ValidationError("Source and destination accounts must differ.",
                              field="to_account_id")

    out, _ = db.call_proc(
        "sp_transfer_funds",
        (from_account_id, to_account_id, amount, description,
         employee["employee_id"] if employee else None,
         "", Decimal("0"), Decimal("0")),
        actor=employee["employee_code"] if employee else None,
    )
    return {
        "transfer_ref": out[5],
        "from_account_id": from_account_id,
        "to_account_id": to_account_id,
        "amount": amount,
        "from_balance": out[6],
        "to_balance": out[7],
    }


# =============================================================================
#  History
# =============================================================================
SORTABLE = {
    "date": "t.txn_date",
    "amount": "t.amount",
    "type": "t.txn_type",
    "balance": "t.balance_after",
}


def history(account_id: int, *, txn_type=None, date_from=None, date_to=None,
            reference_no=None, sort_by="date", direction="desc",
            limit=25, offset=0) -> tuple[list[dict], int]:
    """Filtered, sorted, paginated statement for one account.

    Note the date handling: `date_to` is turned into a half-open upper bound
    (< date_to + 1 day) instead of DATE(txn_date) <= date_to. Wrapping the
    column in DATE() would make the predicate non-sargable and throw away
    idx_txn_account_date entirely -- see docs/performance_analysis.md, where
    exactly that rewrite is measured.
    """
    account_id = v.as_int(account_id, "account_id")
    if not db.query_one("SELECT 1 FROM accounts WHERE account_id = %s", (account_id,)):
        raise NotFoundError("Account not found.")

    where = ["t.account_id = %s"]
    params: list = [account_id]

    if txn_type:
        where.append("t.txn_type = %s")
        params.append(v.as_choice(txn_type, TXN_TYPES, "txn_type"))
    if date_from:
        where.append("t.txn_date >= %s")
        params.append(v.as_date(date_from, "date_from"))
    if date_to:
        where.append("t.txn_date < %s + INTERVAL 1 DAY")
        params.append(v.as_date(date_to, "date_to"))
    if reference_no:
        where.append("t.reference_no = %s")
        params.append(str(reference_no).strip().upper())

    clause = " AND ".join(where)

    total = db.query_one(
        f"SELECT COUNT(*) AS n FROM transactions t WHERE {clause}", params)["n"]

    # safe_sort maps the client's word to a hard-coded column name; the client's
    # own string is never interpolated. See app/utils/validators.py.
    order = v.safe_sort(sort_by, SORTABLE, "date")
    dirn = v.safe_direction(direction)

    rows = db.query(
        f"""SELECT t.transaction_id, t.reference_no, t.txn_type, t.amount,
                   t.balance_after, t.channel, t.status, t.description,
                   t.txn_date, t.counterparty_account_id, t.transfer_id,
                   ca.account_number AS counterparty_account_number,
                   CASE WHEN t.txn_type IN ('DEPOSIT','TRANSFER_IN')
                        THEN 'CREDIT' ELSE 'DEBIT' END AS direction
              FROM transactions t
              LEFT JOIN accounts ca ON ca.account_id = t.counterparty_account_id
             WHERE {clause}
             ORDER BY {order} {dirn}, t.transaction_id {dirn}
             LIMIT %s OFFSET %s""",
        params + [limit, offset])
    return rows, total


def get_by_reference(reference_no: str) -> dict:
    row = db.query_one(
        "SELECT * FROM vw_transaction_summary WHERE reference_no = %s",
        (str(reference_no).strip().upper(),))
    if not row:
        raise NotFoundError("No transaction with that reference number.")
    return row


def recent(limit: int = 10) -> list[dict]:
    limit = min(v.as_int(limit, "limit"), 50)
    return db.query(
        """SELECT transaction_id, reference_no, account_number, customer_name,
                  txn_type, direction, amount, balance_after, txn_date
             FROM vw_transaction_summary
            ORDER BY txn_date DESC, transaction_id DESC
            LIMIT %s""", (limit,))
