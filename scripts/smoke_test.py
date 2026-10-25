#!/usr/bin/env python3
"""End-to-end smoke test through the real Flask stack (test client, real DB).

Not a replacement for tests/ -- this is the "does the whole thing actually
work" check that runs against the seeded bank_db, printing every endpoint's
status code so a broken route is obvious at a glance.

    python scripts/smoke_test.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from app.config import Config

app = create_app(Config)
client = app.test_client()

PASS, FAIL = [], []


def check(label: str, resp, want: int, extract=None):
    body = resp.get_json(silent=True)
    if resp.status_code != want:
        FAIL.append(f"{label}: expected {want}, got {resp.status_code} -> "
                    f"{json.dumps(body)[:140]}")
        return None
    note = ""
    if extract:
        try:
            note = f"  {extract(body)}"
        except Exception as exc:                      # noqa: BLE001
            FAIL.append(f"{label}: response shape unexpected ({exc})")
            return None
    PASS.append(f"{label}  [{want}]{note}")
    return body


def main() -> int:
    # ---- unauthenticated access is refused --------------------------------
    check("GET  /api/customers without a session -> 401",
          client.get("/api/customers"), 401)
    check("POST /api/transactions/deposit without a session -> 401",
          client.post("/api/transactions/deposit", json={"account_id": 1, "amount": 1}),
          401)

    check("POST /api/auth/login with a wrong password -> 401",
          client.post("/api/auth/login",
                      json={"email": "emp0001@bmsbank.example.com",
                            "password": "wrong"}), 401)

    login = check("POST /api/auth/login -> 200",
                  client.post("/api/auth/login",
                              json={"email": "admin@bmsbank.example.com",
                                    "password": "Password@123"}),
                  200, lambda b: f"{b['data']['employee_code']} / {b['data']['role']}")
    if login is None:
        print("Cannot continue without a session.")
        return 2

    check("GET  /api/auth/me", client.get("/api/auth/me"), 200,
          lambda b: b["data"]["full_name"])

    # ---- reads -------------------------------------------------------------
    check("GET  /api/customers", client.get("/api/customers?limit=5"), 200,
          lambda b: f"{b['meta']['total']} customers")
    check("GET  /api/customers?search=", client.get("/api/customers?search=CUST0001"),
          200, lambda b: f"{b['meta']['total']} matched")
    check("GET  /api/customers/1", client.get("/api/customers/1"), 200,
          lambda b: b["data"]["full_name"])
    check("GET  /api/customers/1/summary", client.get("/api/customers/1/summary"),
          200, lambda b: f"{len(b['data']['accounts'])} accounts")
    check("GET  /api/customers/999999 -> 404", client.get("/api/customers/999999"), 404)

    accounts = check("GET  /api/accounts", client.get("/api/accounts?limit=5"), 200,
                     lambda b: f"{b['meta']['total']} accounts")
    check("GET  /api/accounts/1", client.get("/api/accounts/1"), 200,
          lambda b: f"balance {b['data']['current_balance']}")
    check("GET  /api/accounts/1/balance", client.get("/api/accounts/1/balance"), 200,
          lambda b: b["data"]["balance"])
    check("GET  /api/accounts/1/transactions",
          client.get("/api/accounts/1/transactions?limit=5"), 200,
          lambda b: f"{b['meta']['total']} rows")
    check("GET  /api/accounts/1/transactions?type=DEPOSIT",
          client.get("/api/accounts/1/transactions?type=DEPOSIT"), 200,
          lambda b: f"{b['meta']['total']} deposits")
    check("GET  /api/accounts/1/transactions with a date range",
          client.get("/api/accounts/1/transactions?from=2025-01-01&to=2025-12-31"),
          200, lambda b: f"{b['meta']['total']} in 2025")

    # ---- sort injection is rejected, not executed --------------------------
    check("GET  ?sort_by=amount;DROP TABLE -> 400 (allow-list)",
          client.get("/api/accounts/1/transactions?sort_by=amount%3B%20DROP%20TABLE%20x"),
          400)

    # ---- money -------------------------------------------------------------
    before = client.get("/api/accounts/1/balance").get_json()["data"]["balance"]

    dep = check("POST /api/transactions/deposit 1500",
                client.post("/api/transactions/deposit",
                            json={"account_id": 1, "amount": 1500,
                                  "channel": "BRANCH", "description": "smoke"}),
                201, lambda b: b["data"]["reference_no"])

    check("POST deposit of 0 -> 400",
          client.post("/api/transactions/deposit",
                      json={"account_id": 1, "amount": 0}), 400)
    check("POST deposit of -50 -> 400",
          client.post("/api/transactions/deposit",
                      json={"account_id": 1, "amount": -50}), 400)
    check("POST deposit of 'abc' -> 400",
          client.post("/api/transactions/deposit",
                      json={"account_id": 1, "amount": "abc"}), 400)
    check("POST deposit into a missing account -> 404",
          client.post("/api/transactions/deposit",
                      json={"account_id": 999999, "amount": 100}), 404)

    check("POST /api/transactions/withdraw 500",
          client.post("/api/transactions/withdraw",
                      json={"account_id": 1, "amount": 500, "channel": "ATM"}),
          201, lambda b: f"balance now {b['data']['balance_after']}")

    check("POST withdraw more than the balance -> 409",
          client.post("/api/transactions/withdraw",
                      json={"account_id": 1, "amount": 5000000}), 409)

    check("POST /api/transactions/transfer 1 -> 2",
          client.post("/api/transactions/transfer",
                      json={"from_account_id": 1, "to_account_id": 2,
                            "amount": 250, "description": "smoke transfer"}),
          201, lambda b: b["data"]["transfer_ref"])

    check("POST transfer to the same account -> 400",
          client.post("/api/transactions/transfer",
                      json={"from_account_id": 1, "to_account_id": 1, "amount": 10}),
          400)
    check("POST transfer beyond the balance -> 409",
          client.post("/api/transactions/transfer",
                      json={"from_account_id": 1, "to_account_id": 2,
                            "amount": 5000000}), 409)

    after = client.get("/api/accounts/1/balance").get_json()["data"]["balance"]
    PASS.append(f"balance moved {before} -> {after} (deposit 1500, withdraw 500, "
                f"transfer out 250)")

    if dep:
        check("GET  /api/transactions/<reference_no>",
              client.get(f"/api/transactions/{dep['data']['reference_no']}"), 200,
              lambda b: b["data"]["txn_type"])
    check("GET  /api/transactions/NOSUCHREF -> 404",
          client.get("/api/transactions/NOSUCHREF0000000000"), 404)

    # ---- reference + reports ----------------------------------------------
    check("GET  /api/branches", client.get("/api/branches"), 200,
          lambda b: f"{len(b['data'])} branches")
    check("GET  /api/account-types", client.get("/api/account-types"), 200,
          lambda b: f"{len(b['data'])} types")

    for path, label in [
        ("dashboard", "dashboard"),
        ("monthly-trend", "monthly trend"),
        ("top-customers", "top customers"),
        ("top-balances", "top balances"),
        ("branch-performance", "branch performance"),
        ("account-types", "account-type mix"),
        ("transaction-types", "transaction-type mix"),
        ("customer-acquisition", "customer acquisition"),
        ("never-withdrawn", "never withdrawn"),
        ("high-activity", "high activity"),
        ("kyc", "kyc breakdown"),
    ]:
        check(f"GET  /api/reports/{path}", client.get(f"/api/reports/{path}"), 200,
              lambda b: (f"{len(b['data'])} rows" if isinstance(b["data"], list)
                         else "ok"))

    # ---- write endpoints ---------------------------------------------------
    import time
    suffix = str(int(time.time()))[-7:]
    new_cust = check("POST /api/customers",
                     client.post("/api/customers", json={
                         "first_name": "Smoke", "last_name": "Tester",
                         "date_of_birth": "1995-03-14",
                         "email": f"smoke{suffix}@example.com",
                         "phone": f"9{suffix}00",
                         "address_line1": "1 Test Lane", "city": "Bengaluru",
                         "state": "Karnataka", "pincode": "560001"}),
                     201, lambda b: b["data"]["customer_code"])

    check("POST /api/customers with a bad email -> 400",
          client.post("/api/customers", json={
              "first_name": "Bad", "last_name": "Email",
              "date_of_birth": "1995-01-01", "email": "not-an-email",
              "phone": "9000000001", "address_line1": "x", "city": "y",
              "state": "z", "pincode": "560001"}), 400)

    check("POST /api/customers under 18 -> 400",
          client.post("/api/customers", json={
              "first_name": "Too", "last_name": "Young",
              "date_of_birth": "2015-01-01", "email": f"young{suffix}@example.com",
              "phone": "9000000002", "address_line1": "x", "city": "y",
              "state": "z", "pincode": "560001"}), 400)

    if new_cust:
        cid = new_cust["data"]["customer_id"]
        check("PUT  /api/customers/<id>",
              client.put(f"/api/customers/{cid}", json={"city": "Mumbai"}),
              200, lambda b: b["data"]["city"])

        check("POST /api/accounts before KYC -> 409",
              client.post("/api/accounts", json={
                  "customer_id": cid, "branch_id": 1,
                  "account_type": "SAVINGS", "initial_deposit": 5000}), 409)

        check("PATCH /api/customers/<id>/kyc -> VERIFIED",
              client.patch(f"/api/customers/{cid}/kyc",
                           json={"kyc_status": "VERIFIED"}),
              200, lambda b: b["data"]["kyc_status"])

        new_acct = check("POST /api/accounts after KYC",
                         client.post("/api/accounts", json={
                             "customer_id": cid, "branch_id": 1,
                             "account_type": "SAVINGS", "initial_deposit": 5000}),
                         201, lambda b: f"{b['data']['account_number']} "
                                        f"bal {b['data']['current_balance']}")

        check("POST /api/accounts below the minimum opening balance -> 409",
              client.post("/api/accounts", json={
                  "customer_id": cid, "branch_id": 1,
                  "account_type": "CURRENT", "initial_deposit": 100}), 409)

        check("DELETE a customer who holds an account -> 409",
              client.delete(f"/api/customers/{cid}"), 409)

        if new_acct:
            aid = new_acct["data"]["account_id"]
            check("PUT  /api/accounts/<id> status FROZEN",
                  client.put(f"/api/accounts/{aid}", json={"status": "FROZEN"}),
                  200, lambda b: b["data"]["account_status"])
            check("POST deposit into a FROZEN account -> 409",
                  client.post("/api/transactions/deposit",
                              json={"account_id": aid, "amount": 100}), 409)
            check("PUT  /api/accounts/<id> status ACTIVE",
                  client.put(f"/api/accounts/{aid}", json={"status": "ACTIVE"}), 200)
            check("PATCH close an account holding a balance -> 409",
                  client.patch(f"/api/accounts/{aid}/close"), 409)
            client.post("/api/transactions/withdraw",
                        json={"account_id": aid, "amount": 5000})
            # 5000 breaches the 1000 savings minimum, so empty it via transfer
            client.post("/api/transactions/transfer",
                        json={"from_account_id": aid, "to_account_id": 1,
                              "amount": 4000})

    # ---- role enforcement ---------------------------------------------------
    client.post("/api/auth/logout")
    teller = client.post("/api/auth/login",
                         json={"email": "emp0002@bmsbank.example.com",
                               "password": "Password@123"})
    if teller.status_code == 200:
        role = teller.get_json()["data"]["role"]
        PASS.append(f"logged in as a {role}")
        check("TELLER may deposit -> 201",
              client.post("/api/transactions/deposit",
                          json={"account_id": 1, "amount": 100}), 201)
        check("TELLER may NOT change KYC -> 403",
              client.patch("/api/customers/1/kyc", json={"kyc_status": "VERIFIED"}),
              403)
        check("TELLER may NOT delete a customer -> 403",
              client.delete("/api/customers/1"), 403)
        check("TELLER may NOT close an account -> 403",
              client.patch("/api/accounts/1/close"), 403)

    # ---- pages render -------------------------------------------------------
    for path in ("/dashboard", "/customers", "/accounts", "/transactions", "/reports"):
        check(f"GET  {path} (page)", client.get(path), 200)
    client.post("/api/auth/logout")
    check("GET  /dashboard after logout -> redirect", client.get("/dashboard"), 302)

    print()
    for line in PASS:
        print(f"  PASS  {line}")
    for line in FAIL:
        print(f"  FAIL  {line}")
    print(f"\n  {len(PASS)} passed, {len(FAIL)} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
