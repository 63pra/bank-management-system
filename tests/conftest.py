"""Test fixtures.

Deliberately runs against a REAL MySQL database (`bank_db_test`), not mocks.
Most of what this project claims is true is enforced by the database — CHECK
constraints, foreign keys, triggers, transaction atomicity. A mocked connection
would happily accept a negative balance, so a suite built on mocks would pass
while proving nothing at all.

The schema is rebuilt once per session and each test gets fresh rows.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv                                   # noqa: E402
load_dotenv(ROOT / ".env")

TEST_DB = os.getenv("DB_TEST_NAME", "bank_db_test")
os.environ["DB_NAME"] = TEST_DB          # before app.config is imported

from app import create_app                                       # noqa: E402
from app.config import TestConfig                                # noqa: E402
from app.database import db                                      # noqa: E402
from app.services import auth_service                            # noqa: E402


def _mysql(sql: str) -> None:
    cmd = ["mysql",
           f"--host={os.getenv('DB_HOST', '127.0.0.1')}",
           f"--port={os.getenv('DB_PORT', '3306')}",
           f"--user={os.getenv('DB_USER', 'root')}"]
    env = os.environ.copy()
    if os.getenv("DB_PASSWORD"):
        env["MYSQL_PWD"] = os.getenv("DB_PASSWORD")
    p = subprocess.run(cmd, input=sql, text=True, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[:1000])


@pytest.fixture(scope="session", autouse=True)
def database():
    """Build bank_db_test from the same SQL files the real database uses.

    Not a hand-maintained second copy of the schema: a drifted test schema
    tests the wrong thing. The seed is deliberately NOT loaded -- these tests
    create exactly the rows they need, so a failure points at one behaviour.
    """
    for name in ("01_schema.sql", "02_indexes.sql", "03_views.sql",
                 "04_procedures.sql", "05_triggers.sql"):
        sql = (ROOT / "database" / name).read_text(encoding="utf-8")
        _mysql(sql.replace("bank_db", TEST_DB))
    yield


@pytest.fixture(scope="session")
def app(database):
    return create_app(TestConfig)


@pytest.fixture(scope="session")
def _fixtures(app):
    """One branch, one employee of each role. Created once; tests that need
    isolated data create their own customers and accounts."""
    with app.app_context():
        db.execute(
            """INSERT INTO branches (branch_code, branch_name, ifsc_code,
                                     address_line1, city, state, pincode, phone, opened_date)
               VALUES ('TST001','Test Branch','TEST0000001','1 Test Road',
                       'Bengaluru','Karnataka','560001','9800000000','2020-01-01')""")
        branch_id = db.query_one(
            "SELECT branch_id FROM branches WHERE branch_code='TST001'")["branch_id"]

        employees = {}
        for role in ("TELLER", "MANAGER", "ADMIN"):
            employees[role] = auth_service.create_employee({
                "email": f"{role.lower()}@test.example.com",
                "password": "TestPass@123",
                "full_name": f"Test {role.title()}",
                "branch_id": branch_id,
                "role": role,
            }, rounds=TestConfig.BCRYPT_ROUNDS)

        return {"branch_id": branch_id, "employees": employees}


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield


@pytest.fixture
def branch_id(_fixtures):
    return _fixtures["branch_id"]


@pytest.fixture
def employee(_fixtures):
    return {"employee_id": _fixtures["employees"]["ADMIN"]["employee_id"],
            "employee_code": _fixtures["employees"]["ADMIN"]["employee_code"],
            "role": "ADMIN"}


@pytest.fixture
def client(app):
    return app.test_client()


# --- factories ---------------------------------------------------------------
_counter = {"n": 0}


def _next() -> int:
    _counter["n"] += 1
    return _counter["n"]


@pytest.fixture
def make_customer(ctx, branch_id):
    """Create a KYC-verified customer. Each call gets unique email/phone so the
    UNIQUE constraints do not collide between tests."""
    def _make(verified: bool = True, status: str = "ACTIVE"):
        n = _next()
        cid = db.execute(
            """INSERT INTO customers
                 (customer_code, first_name, last_name, date_of_birth, email, phone,
                  address_line1, city, state, pincode, kyc_status, kyc_verified_at, status)
               VALUES (%s,%s,%s,'1990-01-01',%s,%s,'1 Test Road','Bengaluru',
                       'Karnataka','560001',%s,%s,%s)""",
            (f"TCU{n:07d}", "Test", f"Customer{n}",
             f"test.customer{n}@example.com", f"90000{n:05d}",
             "VERIFIED" if verified else "PENDING",
             "2025-01-01 00:00:00" if verified else None,
             status))
        return cid
    return _make


@pytest.fixture
def make_account(ctx, branch_id):
    """Create an account with a starting balance written through the LEDGER
    (sp_deposit), not straight into accounts.balance -- otherwise
    vw_account_balance_check would report a discrepancy and the reconciliation
    tests would be meaningless."""
    def _make(customer_id: int, balance: float = 0, type_code: str = "SAVINGS",
              status: str = "ACTIVE"):
        n = _next()
        type_id = db.query_one(
            "SELECT account_type_id FROM account_types WHERE type_code=%s",
            (type_code,))["account_type_id"]
        account_id = db.execute(
            """INSERT INTO accounts
                 (account_number, customer_id, branch_id, account_type_id,
                  balance, status, opened_date)
               VALUES (%s,%s,%s,%s,0.00,'ACTIVE','2024-01-01')""",
            (f"9{n:011d}", customer_id, branch_id, type_id))
        if balance:
            db.call_proc("sp_deposit",
                         (account_id, balance, "BRANCH", "opening", None, "", 0))
        if status != "ACTIVE":
            db.execute("UPDATE accounts SET status=%s WHERE account_id=%s",
                       (status, account_id))
        return account_id
    return _make


@pytest.fixture
def balance_of(ctx):
    def _get(account_id: int):
        return db.query_one("SELECT balance FROM accounts WHERE account_id=%s",
                            (account_id,))["balance"]
    return _get


@pytest.fixture
def logged_in(client, _fixtures):
    """A test client with an ADMIN session."""
    client.post("/api/auth/login", json={"email": "admin@test.example.com",
                                         "password": "TestPass@123"})
    return client
