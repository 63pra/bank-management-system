"""Account lifecycle: open, read, search, change status, close."""

from __future__ import annotations

import secrets

from app.database import db
from app.utils import validators as v
from app.utils.errors import BusinessRuleError, NotFoundError

STATUSES = {"ACTIVE", "FROZEN", "DORMANT", "CLOSED"}

SORTABLE = {
    "balance": "current_balance",
    "opened": "opened_date",
    "number": "account_number",
    "name": "customer_name",
}


def _generate_account_number() -> str:
    """12 digits, first digit non-zero, checked for collision.

    secrets rather than random: account numbers are semi-public identifiers,
    and a predictable sequence lets someone enumerate other people's accounts.
    The UNIQUE constraint is still the thing that guarantees no duplicate; this
    loop just avoids making the database reject the insert.
    """
    for _ in range(20):
        number = str(secrets.randbelow(9 * 10**11) + 10**11)
        if not db.query_one("SELECT 1 FROM accounts WHERE account_number = %s",
                            (number,)):
            return number
    raise BusinessRuleError("Could not allocate an account number; try again.")


def list_accounts(*, search=None, status=None, account_type=None, branch_id=None,
                  customer_id=None, sort_by="opened", direction="desc",
                  limit=25, offset=0) -> tuple[list[dict], int]:
    where, params = [], []

    if search:
        term = f"{str(search).strip()}%"
        where.append("(account_number LIKE %s OR customer_name LIKE %s "
                     "OR customer_code LIKE %s)")
        params += [term] * 3
    if status:
        where.append("account_status = %s")
        params.append(v.as_choice(status, STATUSES, "status"))
    if account_type:
        where.append("account_type = %s")
        params.append(v.as_choice(account_type, {"SAVINGS", "CURRENT", "SALARY"},
                                  "account_type"))
    if branch_id:
        where.append("branch_id = %s")
        params.append(v.as_int(branch_id, "branch_id"))
    if customer_id:
        where.append("customer_id = %s")
        params.append(v.as_int(customer_id, "customer_id"))

    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = db.query_one(
        f"SELECT COUNT(*) AS n FROM vw_customer_account_summary {clause}",
        params)["n"]

    order = v.safe_sort(sort_by, SORTABLE, "opened")
    dirn = v.safe_direction(direction)
    rows = db.query(
        f"""SELECT * FROM vw_customer_account_summary {clause}
            ORDER BY {order} {dirn} LIMIT %s OFFSET %s""",
        params + [limit, offset])
    return rows, total


def get(account_id: int) -> dict:
    account_id = v.as_int(account_id, "account_id")
    row = db.query_one(
        "SELECT * FROM vw_customer_account_summary WHERE account_id = %s",
        (account_id,))
    if not row:
        raise NotFoundError("Account not found.")
    return row


def get_by_number(account_number: str) -> dict:
    row = db.query_one(
        "SELECT * FROM vw_customer_account_summary WHERE account_number = %s",
        (str(account_number).strip(),))
    if not row:
        raise NotFoundError("Account not found.")
    return row


def balance(account_id: int) -> dict:
    account = get(account_id)
    return {
        "account_id": account["account_id"],
        "account_number": account["account_number"],
        "balance": account["current_balance"],
        "available": account["balance_above_minimum"],
        "minimum_balance": account["min_balance"],
        "status": account["account_status"],
    }


def create(data: dict, employee=None) -> dict:
    customer_id = v.as_int(v.require(data, "customer_id"), "customer_id")
    branch_id = v.as_int(v.require(data, "branch_id"), "branch_id")
    type_code = v.as_choice(v.require(data, "account_type"),
                            {"SAVINGS", "CURRENT", "SALARY"}, "account_type")
    initial = data.get("initial_deposit")

    customer = db.query_one(
        "SELECT customer_id, status, kyc_status FROM customers WHERE customer_id = %s",
        (customer_id,))
    if not customer:
        raise NotFoundError("Customer not found.")
    if customer["status"] != "ACTIVE":
        raise BusinessRuleError("Cannot open an account for an inactive customer.")
    if customer["kyc_status"] != "VERIFIED":
        # A real regulatory rule, and a good demonstration that not every
        # constraint belongs in the schema: this one is policy, and policy
        # changes far more often than structure.
        raise BusinessRuleError(
            "KYC must be VERIFIED before an account can be opened.")

    if not db.query_one("SELECT 1 FROM branches WHERE branch_id = %s AND is_active",
                        (branch_id,)):
        raise NotFoundError("Branch not found.")

    acct_type = db.query_one(
        "SELECT account_type_id, min_balance FROM account_types WHERE type_code = %s",
        (type_code,))

    if initial is not None:
        initial = v.as_amount(initial, "initial_deposit")
        if initial < acct_type["min_balance"]:
            raise BusinessRuleError(
                f"A {type_code} account needs an opening deposit of at least "
                f"{acct_type['min_balance']:,.2f}.", field="initial_deposit")

    number = _generate_account_number()
    account_id = db.execute_as(
        """INSERT INTO accounts
             (account_number, customer_id, branch_id, account_type_id,
              balance, status, opened_date)
           VALUES (%s, %s, %s, %s, 0.00, 'ACTIVE', CURDATE())""",
        (number, customer_id, branch_id, acct_type["account_type_id"]),
        actor=employee["employee_code"] if employee else None)

    # The opening deposit goes through sp_deposit rather than being written
    # into accounts.balance directly, so it appears in the ledger like any
    # other credit and vw_account_balance_check still reconciles.
    if initial:
        from app.services import transaction_service
        transaction_service.deposit(account_id, initial, "BRANCH",
                                    "Account opening deposit", employee)

    return get(account_id)


def set_status(account_id: int, status: str, employee=None) -> dict:
    account = get(account_id)
    status = v.as_choice(status, {"ACTIVE", "FROZEN", "DORMANT"}, "status")
    if account["account_status"] == "CLOSED":
        raise BusinessRuleError("A closed account cannot be reopened.")
    db.execute_as("UPDATE accounts SET status = %s WHERE account_id = %s",
                  (status, v.as_int(account_id, "account_id")),
                  actor=employee["employee_code"] if employee else None)
    return get(account_id)


def close(account_id: int, employee=None) -> dict:
    """Delegates to sp_close_account, which refuses a non-zero balance."""
    db.call_proc("sp_close_account",
                 (v.as_int(account_id, "account_id"),
                  employee["employee_id"] if employee else None),
                 actor=employee["employee_code"] if employee else None)
    return get(account_id)


def branches() -> list[dict]:
    return db.query(
        """SELECT branch_id, branch_code, branch_name, city, state, ifsc_code
             FROM branches WHERE is_active = TRUE ORDER BY branch_name""")


def account_types() -> list[dict]:
    return db.query(
        """SELECT account_type_id, type_code, type_name, min_balance,
                  interest_rate, daily_withdrawal_limit
             FROM account_types WHERE is_active = TRUE ORDER BY account_type_id""")
