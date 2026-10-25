"""Security properties: injection resistance, password handling, authorization.

The injection tests deliberately use payloads that WOULD be destructive if the
queries were string-built. Each asserts two things: the request is rejected or
harmlessly returns nothing, AND the table it targeted is still intact.
"""

import pytest

from app.database import db
from app.services import auth_service, customer_service, transaction_service as txn
from app.utils.errors import AuthenticationError, ValidationError

INJECTIONS = [
    "' OR '1'='1",
    "'; DROP TABLE transactions; --",
    "1; DELETE FROM accounts WHERE 1=1; --",
    "' UNION SELECT password_hash, 1, 1, 1, 1 FROM employees --",
    "admin'--",
    "\\'; UPDATE accounts SET balance = 999999999; --",
    "1' AND SLEEP(5) --",
    "%' OR 1=1 --",
]


# =============================================================================
#  SQL injection
# =============================================================================
@pytest.mark.parametrize("payload", INJECTIONS)
def test_customer_search_is_injection_safe(ctx, payload):
    """The search term reaches a LIKE via a bound parameter. Whatever it
    contains is a string to match, never SQL to run."""
    rows, total = customer_service.list_customers(search=payload)
    assert isinstance(rows, list)
    assert db.query_one("SELECT COUNT(*) n FROM transactions") is not None
    assert db.query_one("SELECT COUNT(*) n FROM accounts")["n"] >= 0


@pytest.mark.parametrize("payload", INJECTIONS)
def test_reference_lookup_is_injection_safe(ctx, payload):
    from app.utils.errors import NotFoundError
    with pytest.raises(NotFoundError):
        txn.get_by_reference(payload)
    assert db.query_one(
        """SELECT COUNT(*) n FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME='transactions'""")["n"] == 1


@pytest.mark.parametrize("payload", INJECTIONS)
def test_sort_parameter_is_allow_listed(ctx, make_customer, make_account, payload):
    """ORDER BY cannot be a bound parameter -- identifiers are not bindable --
    so it is the one place SQL is string-built. safe_sort() checks the client's
    word against a hard-coded map and interpolates the MATCHED CONSTANT, never
    the client's own text."""
    acct = make_account(make_customer(), 1000)
    with pytest.raises(ValidationError):
        txn.history(acct, sort_by=payload)


@pytest.mark.parametrize("payload", INJECTIONS)
def test_login_is_injection_safe(ctx, payload):
    with pytest.raises(AuthenticationError):
        auth_service.authenticate(payload, payload)


def test_injection_via_stored_data_does_not_execute(ctx, employee):
    """Second-order injection: store SQL in a name, then read it back. If any
    read path concatenated stored values into SQL, this is where it would fire."""
    nasty = "Robert'); DROP TABLE accounts;--"
    c = customer_service.create({
        "first_name": nasty, "last_name": "Tables",
        "date_of_birth": "1990-01-01", "email": "bobby.tables@example.com",
        "phone": "9877777777", "address_line1": "1 Exploit Way",
        "city": "Bengaluru", "state": "Karnataka", "pincode": "560001",
    }, employee)

    fetched = customer_service.get(c["customer_id"])
    assert fetched["first_name"] == nasty              # stored verbatim
    assert db.query_one(
        """SELECT COUNT(*) n FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME='accounts'""")["n"] == 1


# =============================================================================
#  Passwords
# =============================================================================
def test_passwords_are_bcrypt_hashed_never_stored_plain(ctx, branch_id):
    emp = auth_service.create_employee({
        "email": "hash.check@test.example.com", "password": "SuperSecret@42",
        "full_name": "Hash Check", "branch_id": branch_id, "role": "TELLER",
    }, rounds=4)
    stored = db.query_one("SELECT password_hash FROM employees WHERE employee_id=%s",
                          (emp["employee_id"],))["password_hash"]
    assert stored.startswith("$2b$")
    assert "SuperSecret@42" not in stored
    assert len(stored) == 60


def test_identical_passwords_get_different_hashes(ctx, branch_id):
    """Per-password random salt. If two hashes matched, one rainbow table would
    crack both."""
    a = auth_service.hash_password("SamePassword@1", rounds=4)
    b = auth_service.hash_password("SamePassword@1", rounds=4)
    assert a != b


def test_wrong_password_is_rejected(ctx):
    with pytest.raises(AuthenticationError):
        auth_service.authenticate("admin@test.example.com", "WrongPassword")


def test_unknown_email_and_wrong_password_give_the_same_message(ctx):
    """Distinguishing them hands an attacker a list of valid accounts."""
    with pytest.raises(AuthenticationError) as no_user:
        auth_service.authenticate("nobody@nowhere.example.com", "whatever")
    with pytest.raises(AuthenticationError) as bad_pw:
        auth_service.authenticate("admin@test.example.com", "whatever")
    assert str(no_user.value) == str(bad_pw.value)


def test_authenticate_never_returns_the_hash(ctx):
    result = auth_service.authenticate("admin@test.example.com", "TestPass@123")
    assert "password_hash" not in result


def test_no_view_exposes_password_hash(ctx):
    assert db.query_one("""
        SELECT COUNT(*) n FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'password_hash'
           AND TABLE_NAME IN (SELECT TABLE_NAME FROM information_schema.VIEWS
                               WHERE TABLE_SCHEMA = DATABASE())""")["n"] == 0


# =============================================================================
#  Authentication and authorization at the HTTP layer
# =============================================================================
@pytest.mark.parametrize("method,path", [
    ("get", "/api/customers"),
    ("get", "/api/accounts"),
    ("get", "/api/reports/dashboard"),
    ("post", "/api/transactions/deposit"),
    ("post", "/api/transactions/transfer"),
    ("delete", "/api/customers/1"),
])
def test_endpoints_require_a_session(client, method, path):
    resp = getattr(client, method)(path, json={})
    assert resp.status_code == 401
    assert resp.get_json()["error"] == "UNAUTHENTICATED"


def test_teller_cannot_change_kyc(client, _fixtures):
    client.post("/api/auth/login", json={"email": "teller@test.example.com",
                                         "password": "TestPass@123"})
    resp = client.patch("/api/customers/1/kyc", json={"kyc_status": "VERIFIED"})
    assert resp.status_code == 403
    assert resp.get_json()["error"] == "FORBIDDEN"


def test_teller_cannot_delete_a_customer(client, _fixtures):
    client.post("/api/auth/login", json={"email": "teller@test.example.com",
                                         "password": "TestPass@123"})
    assert client.delete("/api/customers/1").status_code == 403


def test_manager_cannot_delete_a_customer(client, _fixtures):
    """Deletion is ADMIN-only; MANAGER stops at KYC and account closure."""
    client.post("/api/auth/login", json={"email": "manager@test.example.com",
                                         "password": "TestPass@123"})
    assert client.delete("/api/customers/1").status_code == 403


def test_logout_ends_the_session(client, _fixtures):
    client.post("/api/auth/login", json={"email": "admin@test.example.com",
                                         "password": "TestPass@123"})
    assert client.get("/api/auth/me").status_code == 200
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


# =============================================================================
#  Error handling must not leak internals
# =============================================================================
def test_error_responses_do_not_leak_sql_or_tracebacks(logged_in):
    resp = logged_in.post("/api/transactions/deposit",
                          json={"account_id": 99999999, "amount": 100})
    body = resp.get_json()
    text = str(body).lower()
    for leak in ("traceback", "select ", "mysql", "1064", "file \"", ".py"):
        assert leak not in text, f"response leaked {leak!r}: {body}"


def test_security_headers_are_set(client):
    resp = client.get("/login")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
