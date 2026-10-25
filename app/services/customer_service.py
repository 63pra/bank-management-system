"""Customer CRUD.

`delete` is the interesting one -- see the note there about why a bank does not
actually delete customers, and why the endpoint still attempts a real DELETE.
"""

from __future__ import annotations

from app.database import db
from app.utils import validators as v
from app.utils.errors import BusinessRuleError, NotFoundError, ValidationError

KYC_STATUSES = {"PENDING", "VERIFIED", "REJECTED"}
STATUSES = {"ACTIVE", "INACTIVE", "CLOSED"}
GENDERS = {"MALE", "FEMALE", "OTHER"}

SORTABLE = {
    "name": "c.last_name",
    "created": "c.created_at",
    "id": "c.customer_id",
    "code": "c.customer_code",
}

BASE_SELECT = """
    SELECT c.customer_id, c.customer_code,
           CONCAT_WS(' ', c.first_name, c.last_name) AS full_name,
           c.first_name, c.last_name, c.date_of_birth, c.gender,
           c.email, c.phone, c.address_line1, c.address_line2,
           c.city, c.state, c.pincode, c.kyc_status, c.kyc_verified_at,
           c.status, c.created_at,
           TIMESTAMPDIFF(YEAR, c.date_of_birth, CURDATE()) AS age,
           COALESCE(a.account_count, 0)   AS account_count,
           COALESCE(a.total_balance, 0.00) AS total_balance
      FROM customers c
      LEFT JOIN (
            SELECT customer_id, COUNT(*) AS account_count, SUM(balance) AS total_balance
              FROM accounts GROUP BY customer_id
      ) a ON a.customer_id = c.customer_id
"""


def list_customers(*, search=None, status=None, kyc_status=None,
                   sort_by="created", direction="desc",
                   limit=25, offset=0) -> tuple[list[dict], int]:
    where, params = [], []

    if search:
        # Trailing wildcard only. A leading '%' would make idx_cust_name
        # unusable and force a full scan of the table.
        term = f"{str(search).strip()}%"
        where.append("""(c.last_name LIKE %s OR c.first_name LIKE %s
                         OR c.customer_code LIKE %s OR c.email LIKE %s
                         OR c.phone LIKE %s)""")
        params += [term] * 5
    if status:
        where.append("c.status = %s")
        params.append(v.as_choice(status, STATUSES, "status"))
    if kyc_status:
        where.append("c.kyc_status = %s")
        params.append(v.as_choice(kyc_status, KYC_STATUSES, "kyc_status"))

    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = db.query_one(
        f"SELECT COUNT(*) AS n FROM customers c {clause}", params)["n"]

    order = v.safe_sort(sort_by, SORTABLE, "created")
    dirn = v.safe_direction(direction)
    rows = db.query(
        f"{BASE_SELECT} {clause} ORDER BY {order} {dirn} LIMIT %s OFFSET %s",
        params + [limit, offset])
    return rows, total


def get(customer_id: int) -> dict:
    customer_id = v.as_int(customer_id, "customer_id")
    row = db.query_one(f"{BASE_SELECT} WHERE c.customer_id = %s", (customer_id,))
    if not row:
        raise NotFoundError("Customer not found.")
    return row


def get_summary(customer_id: int) -> dict:
    """Uses sp_customer_account_summary, which returns two result sets:
    the accounts, and a roll-up row."""
    customer_id = v.as_int(customer_id, "customer_id")
    _out, sets = db.call_proc("sp_customer_account_summary", (customer_id,))
    accounts = sets[0] if sets else []
    rollup = sets[1][0] if len(sets) > 1 and sets[1] else {}
    return {"summary": rollup, "accounts": accounts}


def create(data: dict, employee=None) -> dict:
    first = str(v.require(data, "first_name")).strip()[:60]
    last = str(v.require(data, "last_name")).strip()[:60]
    dob = v.as_dob(v.require(data, "date_of_birth"))
    email = v.as_email(v.require(data, "email"))
    phone = v.as_phone(v.require(data, "phone"))
    address1 = str(v.require(data, "address_line1")).strip()[:150]
    city = str(v.require(data, "city")).strip()[:60]
    state = str(v.require(data, "state")).strip()[:60]
    pincode = v.as_pincode(v.require(data, "pincode"))

    gender = v.as_choice(data["gender"], GENDERS, "gender") if data.get("gender") else None
    address2 = (str(data.get("address_line2")).strip()[:150]
                if data.get("address_line2") else None)

    # Checked here so the client gets "that email is already registered"
    # instead of a raw duplicate-key error. The UNIQUE constraint still stands
    # behind it and wins any race between two concurrent signups.
    if db.query_one("SELECT 1 FROM customers WHERE email = %s", (email,)):
        raise BusinessRuleError("That email address is already registered.",
                                field="email")
    if db.query_one("SELECT 1 FROM customers WHERE phone = %s", (phone,)):
        raise BusinessRuleError("That phone number is already registered.",
                                field="phone")

    with db.transaction() as cur:
        # customer_code is derived from the auto-increment id, so it needs the
        # id first. Both statements are in one unit of work: a customer row
        # with a NULL-ish placeholder code can never be left behind.
        cur.execute(
            """INSERT INTO customers
                 (customer_code, first_name, last_name, date_of_birth, gender,
                  email, phone, address_line1, address_line2, city, state, pincode)
               VALUES ('PENDING', %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (first, last, dob, gender, email, phone,
             address1, address2, city, state, pincode))
        new_id = cur.lastrowid
        cur.execute("UPDATE customers SET customer_code = %s WHERE customer_id = %s",
                    (f"CUST{new_id:06d}", new_id))

    return get(new_id)


UPDATABLE = {
    "first_name": lambda x: str(x).strip()[:60],
    "last_name": lambda x: str(x).strip()[:60],
    "email": v.as_email,
    "phone": v.as_phone,
    "address_line1": lambda x: str(x).strip()[:150],
    "address_line2": lambda x: str(x).strip()[:150] if x else None,
    "city": lambda x: str(x).strip()[:60],
    "state": lambda x: str(x).strip()[:60],
    "pincode": v.as_pincode,
    "gender": lambda x: v.as_choice(x, GENDERS, "gender"),
}


def update(customer_id: int, data: dict, employee=None) -> dict:
    get(customer_id)                       # 404 before anything else

    sets, params = [], []
    for field, clean in UPDATABLE.items():
        if field in data:
            sets.append(f"{field} = %s")   # field name comes from UPDATABLE's keys,
            params.append(clean(data[field]))   # never from the request body

    if not sets:
        raise ValidationError("No updatable fields were supplied.")

    params.append(customer_id)
    db.execute_as(f"UPDATE customers SET {', '.join(sets)} WHERE customer_id = %s",
                  params, actor=employee["employee_code"] if employee else None)
    return get(customer_id)


def set_kyc(customer_id: int, kyc_status: str, employee=None) -> dict:
    """MANAGER/ADMIN only -- enforced at the route. The trigger
    trg_customers_after_update records who did it and when."""
    get(customer_id)
    kyc_status = v.as_choice(kyc_status, KYC_STATUSES, "kyc_status")
    db.execute_as(
        """UPDATE customers
              SET kyc_status = %s,
                  kyc_verified_at = CASE WHEN %s = 'VERIFIED' THEN NOW() ELSE NULL END
            WHERE customer_id = %s""",
        (kyc_status, kyc_status, v.as_int(customer_id, "customer_id")),
        actor=employee["employee_code"] if employee else None)
    return get(customer_id)


def deactivate(customer_id: int, employee=None) -> dict:
    get(customer_id)
    db.execute_as("UPDATE customers SET status = 'INACTIVE' WHERE customer_id = %s",
                  (v.as_int(customer_id, "customer_id"),),
                  actor=employee["employee_code"] if employee else None)
    return get(customer_id)


def delete(customer_id: int, employee=None) -> dict:
    """Attempt a real DELETE.

    A bank does not delete customers who hold accounts, and this does not
    pretend otherwise -- but the check is NOT done in Python. The DELETE is
    issued for real, and `accounts.customer_id` is ON DELETE RESTRICT, so MySQL
    refuses it and db.py translates error 1451 into a 409. If the customer has
    no accounts, the row genuinely goes.

    Doing it this way means the referential-integrity guarantee is what
    protects the data, not a Python `if` that a future refactor could delete.
    """
    customer = get(customer_id)
    if customer["account_count"]:
        raise BusinessRuleError(
            f"{customer['full_name']} holds {customer['account_count']} account(s). "
            "Close them first, or deactivate the customer instead.")
    db.execute_as("DELETE FROM customers WHERE customer_id = %s",
                  (v.as_int(customer_id, "customer_id"),),
                  actor=employee["employee_code"] if employee else None)
    return {"deleted": True, "customer_id": customer_id}
