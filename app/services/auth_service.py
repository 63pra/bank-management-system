"""Employee authentication.

Three things worth pointing at in an interview:
  1. bcrypt, not SHA-256. A general-purpose hash is designed to be fast, which
     is exactly wrong for passwords -- it lets an attacker with the hash file
     try billions of guesses per second. bcrypt is deliberately slow and its
     cost factor can be raised as hardware improves.
  2. The salt is per-password and stored inside the hash string, so two
     employees with the same password get different hashes and one rainbow
     table cannot cover both.
  3. The failure path is constant-shaped: an unknown email still runs a bcrypt
     comparison against a dummy hash, so response time does not reveal whether
     an address exists.
"""

from __future__ import annotations

import logging

import bcrypt

from app.database import db
from app.utils import validators as v
from app.utils.errors import AuthenticationError

log = logging.getLogger(__name__)

# A real bcrypt hash of a value nobody can supply. Comparing against this on the
# unknown-email path costs the same as a real check, which is what defeats user
# enumeration by timing.
_DUMMY_HASH = ("$2b$12$C6UzMDM.H6dfI/f/IKcEe."
               "9YZ0nSl7HTGBEjLYtDLjWQGRfDgXqxu").encode()


def hash_password(plain: str, rounds: int = 12) -> str:
    """gensalt() is random every time -- unlike scripts/generate_seed.py, which
    uses a deterministic salt purely so the seed file is reproducible. Never do
    that for a real password."""
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds)).decode()


def authenticate(email: str, password: str) -> dict:
    if not email or not password:
        raise AuthenticationError("Email and password are required.")
    email = str(email).strip().lower()

    row = db.query_one(
        """SELECT e.employee_id, e.employee_code, e.full_name, e.email,
                  e.password_hash, e.role, e.is_active, e.branch_id,
                  b.branch_name
             FROM employees e
             JOIN branches b ON b.branch_id = e.branch_id
            WHERE e.email = %s""",
        (email,))

    stored = row["password_hash"].encode() if row else _DUMMY_HASH
    matched = bcrypt.checkpw(password.encode(), stored)

    # One message for "no such user" and for "wrong password". Telling them
    # apart hands an attacker a list of valid accounts.
    if not row or not matched:
        log.warning("Failed login attempt for %s", email)
        raise AuthenticationError("Incorrect email or password.")

    if not row["is_active"]:
        raise AuthenticationError("This account has been deactivated.")

    db.execute("UPDATE employees SET last_login_at = NOW() WHERE employee_id = %s",
               (row["employee_id"],))

    row.pop("password_hash")          # never leaves this function
    return row


def create_employee(data: dict, rounds: int = 12) -> dict:
    email = v.as_email(v.require(data, "email"))
    password = str(v.require(data, "password"))
    if len(password) < 8:
        raise AuthenticationError("Password must be at least 8 characters.")

    full_name = str(v.require(data, "full_name")).strip()[:120]
    branch_id = v.as_int(v.require(data, "branch_id"), "branch_id")
    role = v.as_choice(data.get("role", "TELLER"),
                       {"TELLER", "MANAGER", "ADMIN"}, "role")

    with db.transaction() as cur:
        cur.execute(
            """INSERT INTO employees
                 (employee_code, branch_id, full_name, email, password_hash, role)
               VALUES ('PENDING', %s, %s, %s, %s, %s)""",
            (branch_id, full_name, email, hash_password(password, rounds), role))
        new_id = cur.lastrowid
        cur.execute("UPDATE employees SET employee_code = %s WHERE employee_id = %s",
                    (f"EMP{new_id:04d}", new_id))

    return db.query_one(
        """SELECT employee_id, employee_code, full_name, email, role, branch_id
             FROM employees WHERE employee_id = %s""", (new_id,))
