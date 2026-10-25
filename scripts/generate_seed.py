#!/usr/bin/env python3
"""
Generate database/06_seed.sql -- realistic, entirely fictional bank data.

    python scripts/generate_seed.py
    python scripts/generate_seed.py --customers 600 --transactions 50000

REPRODUCIBILITY
    Faker and Python's `random` are both seeded from SEED_RANDOM_SEED (default
    42), and the bcrypt salts are derived deterministically from the employee
    index. Running this twice produces a byte-identical file, so the dataset a
    reviewer loads is the dataset the benchmarks were measured against.

WHY A SIMULATION AND NOT RANDOM ROWS
    The ledger has to be internally consistent: every transaction's
    balance_after must equal the account's running balance at that instant, no
    withdrawal may breach the product's minimum balance, and every transfer
    must produce exactly two legs whose amounts cancel. So this script does not
    generate rows -- it replays a two-year event stream over an in-memory book
    of accounts, and writes out what happened. `vw_account_balance_check` is
    expected to return zero discrepancies afterwards, and Phase 9 asserts it.

DATA PROVENANCE
    Names, addresses and phone numbers come from the Faker library's en_IN
    locale corpora. No real customer data is used anywhere.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "database" / "06_seed.sql"

try:
    from faker import Faker
except ImportError:
    sys.exit("Faker is not installed.  pip install -r requirements.txt")

try:
    import bcrypt
except ImportError:
    sys.exit("bcrypt is not installed.  pip install -r requirements.txt")

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass


# =============================================================================
#  Fixed reference data -- branches are hand-written rather than Faker-generated
#  so the IFSC codes follow the real format and the cities are real ones.
# =============================================================================
BRANCHES = [
    # code,     name,                  ifsc,          city,        state,           pincode
    ("BLR001", "Bengaluru MG Road",    "BMSB0000001", "Bengaluru", "Karnataka",     "560001"),
    ("BLR002", "Bengaluru Whitefield", "BMSB0000002", "Bengaluru", "Karnataka",     "560066"),
    ("MUM001", "Mumbai Fort",          "BMSB0000003", "Mumbai",    "Maharashtra",   "400001"),
    ("DEL001", "New Delhi Connaught",  "BMSB0000004", "New Delhi", "Delhi",         "110001"),
    ("HYD001", "Hyderabad Banjara",    "BMSB0000005", "Hyderabad", "Telangana",     "500034"),
    ("CHE001", "Chennai T Nagar",      "BMSB0000006", "Chennai",   "Tamil Nadu",    "600017"),
    ("PUN001", "Pune Koregaon Park",   "BMSB0000007", "Pune",      "Maharashtra",   "411001"),
    ("KOL001", "Kolkata Park Street",  "BMSB0000008", "Kolkata",   "West Bengal",   "700016"),
]

# account_type_id -> (code, min_balance, daily_limit).  Must match the rows
# inserted by 01_schema.sql -- the catalogue is schema, not seed.
TYPES = {
    1: ("SAVINGS", Decimal("1000.00"), Decimal("50000.00")),
    2: ("CURRENT", Decimal("5000.00"), Decimal("200000.00")),
    3: ("SALARY",  Decimal("0.00"),    Decimal("100000.00")),
}
TYPE_WEIGHTS = [0.60, 0.15, 0.25]          # savings / current / salary

CHANNELS = ["BRANCH", "ATM", "ONLINE", "UPI"]
CHANNEL_WEIGHTS = [0.15, 0.30, 0.25, 0.30]

DEPOSIT_DESCRIPTIONS = [
    "Cash deposit", "Cheque clearing", "Salary credit", "Interest credit",
    "Refund credit", "NEFT inward", "Cash deposit at branch",
]
WITHDRAWAL_DESCRIPTIONS = [
    "ATM withdrawal", "Cash withdrawal at branch", "Utility bill payment",
    "Card payment", "Rent payment", "Insurance premium", "EMI debit",
]
TRANSFER_DESCRIPTIONS = [
    "Fund transfer", "Rent to landlord", "Family support", "Loan repayment",
    "Split bill", "Vendor payment", "Tuition fees",
]

DEMO_PASSWORD = "Password@123"

# bcrypt's own base64 alphabet (NOT standard base64 -- it starts with "./").
B64 = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"


def deterministic_salt(n: int) -> bytes:
    """A valid, reproducible bcrypt salt for employee number `n`.

    A bcrypt salt is `$2b$<cost>$` followed by exactly 22 characters encoding
    128 bits. 22 x 6 = 132 bits, so the LAST character carries only 2 real bits
    and must be one of '.', 'O', 'e', 'u' -- any other character makes bcrypt
    raise "Invalid salt". Building the salt by hand without that rule is the
    obvious-looking mistake, and it is why this helper exists.

    Deterministic salts are correct HERE and nowhere else: this script's whole
    purpose is byte-identical output on every machine. Real password creation
    must use bcrypt.gensalt(), which is random -- see app/services/auth_service.py.
    """
    body = "".join(B64[(n * 31 + i * 17) % 64] for i in range(21))
    return f"$2b$12${body}{'.Oeu'[n % 4]}".encode()


# =============================================================================
#  SQL emission helpers
# =============================================================================
def q(value) -> str:
    """Quote a value for SQL. Never used on untrusted input -- this file is a
    build artefact, not a runtime query path (runtime SQL is parameterised)."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, Decimal)):
        return str(value)
    if isinstance(value, datetime):
        return f"'{value.strftime('%Y-%m-%d %H:%M:%S')}'"
    if isinstance(value, date):
        return f"'{value.isoformat()}'"
    s = str(value).replace("\\", "\\\\").replace("'", "''")
    return f"'{s}'"


def insert_batches(out, table: str, columns: list[str], rows: list[tuple],
                   batch: int = 500) -> None:
    """Multi-row INSERTs. One statement per 500 rows: far fewer round trips and
    far less redo logging than 50,000 single-row INSERTs, without building one
    unparseable 50,000-row statement."""
    if not rows:
        return
    cols = ", ".join(columns)
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        out.write(f"INSERT INTO {table} ({cols}) VALUES\n")
        out.write(",\n".join("    (" + ", ".join(q(v) for v in r) + ")" for r in chunk))
        out.write(";\n")
    out.write("\n")


# =============================================================================
#  Generation
# =============================================================================
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--customers", type=int,
                    default=int(os.getenv("SEED_CUSTOMERS", 600)))
    ap.add_argument("--transactions", type=int,
                    default=int(os.getenv("SEED_TRANSACTIONS", 50000)))
    ap.add_argument("--seed", type=int,
                    default=int(os.getenv("SEED_RANDOM_SEED", 42)))
    ap.add_argument("--end-date", default="2026-08-01",
                    help="last day of the simulated period (fixed so the "
                         "output does not change with the wall clock)")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    fake = Faker("en_IN")
    Faker.seed(args.seed)

    end_date = datetime.strptime(args.end_date, "%Y-%m-%d").date()
    start_date = end_date - timedelta(days=730)          # 24 months

    # ---------------------------------------------------------------- employees
    employee_rows = []
    emp_id = 0
    for b_index, branch in enumerate(BRANCHES, start=1):
        # one manager + two tellers per branch, plus a single global admin
        for role, n in (("MANAGER", 1), ("TELLER", 2)):
            for _ in range(n):
                emp_id += 1
                name = fake.name()
                pw_hash = bcrypt.hashpw(DEMO_PASSWORD.encode(),
                                        deterministic_salt(emp_id)).decode()
                employee_rows.append((
                    f"EMP{emp_id:04d}", b_index, name,
                    f"emp{emp_id:04d}@bmsbank.example.com", pw_hash, role,
                    True,
                ))
    emp_id += 1
    employee_rows.append((
        f"EMP{emp_id:04d}", 1, fake.name(), "admin@bmsbank.example.com",
        bcrypt.hashpw(DEMO_PASSWORD.encode(), deterministic_salt(emp_id)).decode(),
        "ADMIN", True,
    ))
    n_employees = len(employee_rows)

    # ---------------------------------------------------------------- customers
    customer_rows = []
    used_emails, used_phones = set(), set()
    for cid in range(1, args.customers + 1):
        first, last = fake.first_name(), fake.last_name()

        email = f"{first}.{last}{cid}".lower().replace(" ", "") + "@example.com"
        while email in used_emails:
            email = f"{first}.{last}{cid}{rng.randint(10, 99)}".lower() + "@example.com"
        used_emails.add(email)

        phone = f"9{rng.randint(100000000, 999999999)}"
        while phone in used_phones:
            phone = f"9{rng.randint(100000000, 999999999)}"
        used_phones.add(phone)

        dob = fake.date_of_birth(minimum_age=21, maximum_age=72)
        branch = BRANCHES[rng.randrange(len(BRANCHES))]

        # Customer acquisition is skewed towards recent months, which is what
        # makes the monthly-acquisition chart look like a real growing bank
        # rather than a flat line.
        created = start_date + timedelta(
            days=int(rng.triangular(0, 730, 620)),
            hours=rng.randrange(9, 19), minutes=rng.randrange(60),
        ) if False else datetime.combine(
            start_date + timedelta(days=int(rng.triangular(0, 725, 615))),
            datetime.min.time(),
        ) + timedelta(hours=rng.randrange(9, 19), minutes=rng.randrange(60))

        roll = rng.random()
        if roll < 0.82:
            kyc, kyc_at = "VERIFIED", created + timedelta(days=rng.randrange(1, 15))
        elif roll < 0.95:
            kyc, kyc_at = "PENDING", None
        else:
            kyc, kyc_at = "REJECTED", None

        roll = rng.random()
        status = "ACTIVE" if roll < 0.90 else ("INACTIVE" if roll < 0.97 else "CLOSED")

        customer_rows.append((
            f"CUST{cid:06d}", first, last, dob,
            rng.choice(["MALE", "FEMALE", "OTHER"]) if rng.random() > 0.02 else None,
            email, phone,
            fake.street_address().replace("\n", ", ")[:150],
            fake.city()[:60] if rng.random() < 0.4 else branch[3],
            branch[4], branch[5],
            kyc, kyc_at, status, created,
        ))

    # ---------------------------------------------------------------- accounts
    # An account's opening date is on/after its customer's creation date.
    accounts = []           # (account_id, customer_id, branch_id, type_id, opened_date)
    acct_id = 0
    for cid in range(1, args.customers + 1):
        cust_created = customer_rows[cid - 1][14].date()
        cust_status = customer_rows[cid - 1][13]
        # most customers hold one account, some two, a few three
        roll = rng.random()
        n_accounts = 1 if roll < 0.68 else (2 if roll < 0.94 else 3)

        # Weighted, not rng.sample(). sample() draws types uniformly WITHOUT
        # replacement, which made every customer with 3 accounts hold one of
        # each -- the product mix came out at exactly 33/33/33, which is an
        # immediate tell that the data is synthetic. Drawing with TYPE_WEIGHTS
        # and de-duplicating gives a realistic savings-heavy book.
        chosen_types: list[int] = []
        while len(chosen_types) < n_accounts:
            pick = rng.choices(list(TYPES), weights=TYPE_WEIGHTS, k=1)[0]
            if pick not in chosen_types:
                chosen_types.append(pick)

        for t_id in chosen_types:
            acct_id += 1
            opened = cust_created + timedelta(days=rng.randrange(0, 20))
            if opened > end_date:
                opened = end_date
            accounts.append({
                "id": acct_id,
                "number": f"{rng.randrange(10**11, 10**12):012d}",
                "customer_id": cid,
                "branch_id": rng.randrange(1, len(BRANCHES) + 1),
                "type_id": t_id,
                "opened": opened,
                "balance": Decimal("0.00"),
                "status": "ACTIVE" if cust_status == "ACTIVE" else
                          ("DORMANT" if cust_status == "INACTIVE" else "CLOSED"),
            })

    # account numbers must be unique
    seen = set()
    for a in accounts:
        while a["number"] in seen:
            a["number"] = f"{rng.randrange(10**11, 10**12):012d}"
        seen.add(a["number"])

    by_id = {a["id"]: a for a in accounts}
    # only ACTIVE accounts transact
    tradeable = [a for a in accounts if a["status"] == "ACTIVE"]

    # =========================================================================
    #  Event simulation
    # =========================================================================
    txn_rows, transfer_rows = [], []
    txn_seq, trf_seq = 0, 0
    transfer_id = 0

    def next_txn_ref(when: datetime) -> str:
        nonlocal txn_seq
        txn_seq += 1
        return f"TXN{when.strftime('%Y%m%d')}{txn_seq:09d}"

    def next_trf_ref(when: datetime) -> str:
        nonlocal trf_seq
        trf_seq += 1
        return f"TRF{when.strftime('%Y%m%d')}{trf_seq:07d}"

    def emit_txn(acct, when, ttype, amount, desc, channel,
                 counterparty=None, transfer=None):
        acct["balance"] += amount if ttype in ("DEPOSIT", "TRANSFER_IN") else -amount
        txn_rows.append((
            next_txn_ref(when), acct["id"], ttype, amount, acct["balance"],
            counterparty, transfer, channel, "SUCCESS", desc,
            rng.randrange(1, n_employees + 1) if channel == "BRANCH" else None,
            when,
        ))

    # --- 1. every account opens with a funding deposit -----------------------
    for a in accounts:
        if a["status"] == "CLOSED":
            continue
        opening = Decimal(rng.randrange(5000, 150000)).quantize(Decimal("0.01"))
        when = datetime.combine(a["opened"], datetime.min.time()) + timedelta(
            hours=rng.randrange(10, 17), minutes=rng.randrange(60))
        emit_txn(a, when, "DEPOSIT", opening, "Account opening deposit", "BRANCH")

    # --- 2. the two-year event stream ---------------------------------------
    # Timestamps are drawn with a weekday bias and a salary-day bump on the 1st
    # of each month, so the monthly-trend queries produce a chart with shape.
    remaining = max(0, args.transactions - len(txn_rows))
    events: list[datetime] = []
    while len(events) < remaining:
        day = start_date + timedelta(days=rng.randrange(0, 730))
        if day.weekday() >= 5 and rng.random() < 0.65:
            continue                                   # weekends are quieter
        if day.day <= 3 and rng.random() < 0.35:
            events.append(datetime.combine(day, datetime.min.time())
                          + timedelta(hours=rng.randrange(9, 21),
                                      minutes=rng.randrange(60)))
        events.append(datetime.combine(day, datetime.min.time())
                      + timedelta(hours=rng.randrange(7, 23),
                                  minutes=rng.randrange(60),
                                  seconds=rng.randrange(60)))
    events = sorted(events[:remaining])

    for when in events:
        live = [a for a in tradeable
                if datetime.combine(a["opened"], datetime.min.time()) <= when]
        if not live:
            continue
        acct = live[rng.randrange(len(live))]
        _code, min_bal, daily_limit = TYPES[acct["type_id"]]

        roll = rng.random()

        # ---- deposit -------------------------------------------------------
        if roll < 0.42:
            if when.day <= 3 and acct["type_id"] == 3 and rng.random() < 0.7:
                amount = Decimal(rng.randrange(25000, 180000))     # salary credit
                desc = "Salary credit"
            else:
                amount = Decimal(rng.randrange(500, 60000))
                desc = rng.choice(DEPOSIT_DESCRIPTIONS)
            emit_txn(acct, when, "DEPOSIT", amount.quantize(Decimal("0.01")), desc,
                     rng.choices(CHANNELS, CHANNEL_WEIGHTS)[0])

        # ---- withdrawal ----------------------------------------------------
        elif roll < 0.80:
            headroom = acct["balance"] - min_bal
            if headroom <= Decimal("100"):
                continue                                # nothing safe to withdraw
            ceiling = min(headroom, daily_limit, Decimal("40000"))
            amount = Decimal(rng.randrange(100, max(101, int(ceiling))))
            emit_txn(acct, when, "WITHDRAWAL", amount.quantize(Decimal("0.01")),
                     rng.choice(WITHDRAWAL_DESCRIPTIONS),
                     rng.choices(CHANNELS, CHANNEL_WEIGHTS)[0])

        # ---- transfer (two legs + a parent row) -----------------------------
        else:
            headroom = acct["balance"] - min_bal
            if headroom <= Decimal("500"):
                continue
            dest = live[rng.randrange(len(live))]
            if dest["id"] == acct["id"]:
                continue
            ceiling = min(headroom, Decimal("75000"))
            amount = Decimal(rng.randrange(500, max(501, int(ceiling)))).quantize(Decimal("0.01"))
            desc = rng.choice(TRANSFER_DESCRIPTIONS)

            transfer_id += 1
            transfer_rows.append((
                next_trf_ref(when), acct["id"], dest["id"], amount, "COMPLETED",
                desc, rng.randrange(1, n_employees + 1), when, when,
            ))
            emit_txn(acct, when, "TRANSFER_OUT", amount, desc, "ONLINE",
                     counterparty=dest["id"], transfer=transfer_id)
            emit_txn(dest, when, "TRANSFER_IN", amount, desc, "ONLINE",
                     counterparty=acct["id"], transfer=transfer_id)

    # --------------------------------------------------------------- beneficiaries
    beneficiary_rows = []
    seen_pairs = set()
    for _ in range(int(args.customers * 1.5)):
        cid = rng.randrange(1, args.customers + 1)
        internal = rng.random() < 0.55
        if internal:
            target = accounts[rng.randrange(len(accounts))]
            if target["customer_id"] == cid:
                continue
            number, ifsc, linked = target["number"], BRANCHES[target["branch_id"] - 1][2], target["id"]
            name = f"{customer_rows[target['customer_id'] - 1][1]} {customer_rows[target['customer_id'] - 1][2]}"
        else:
            number = f"{rng.randrange(10**11, 10**12):012d}"
            ifsc = rng.choice(["HDFC0001234", "ICIC0004567", "SBIN0007890", "UTIB0002345"])
            linked, name = None, fake.name()
        if (cid, number) in seen_pairs:
            continue
        seen_pairs.add((cid, number))
        beneficiary_rows.append((
            cid, name, number, ifsc,
            rng.choice([None, "Home", "Office", "Family", "Rent", "Vendor"]),
            linked, True,
        ))

    # =========================================================================
    #  Write the file
    # =========================================================================
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as out:
        out.write(f"""-- =============================================================================
--  GENERATED FILE -- do not edit by hand.
--  Produced by scripts/generate_seed.py  (random seed {args.seed})
--
--  All data is fictional. Names, addresses and phone numbers come from the
--  Faker library's en_IN corpora; no real person's information is present.
--
--  Simulated period : {start_date} .. {end_date}
--  branches         : {len(BRANCHES)}
--  employees        : {n_employees}
--  customers        : {len(customer_rows)}
--  accounts         : {len(accounts)}
--  transfers        : {len(transfer_rows)}
--  transactions     : {len(txn_rows)}
--  beneficiaries    : {len(beneficiary_rows)}
-- =============================================================================

USE {os.getenv('DB_NAME', 'bank_db')};

SET autocommit = 0;
SET unique_checks = 0;
SET foreign_key_checks = 0;   -- restored at the end; this is a bulk load into
                              -- an empty schema, and the generator guarantees
                              -- referential validity by construction.
START TRANSACTION;

""")

        insert_batches(out, "branches",
                       ["branch_code", "branch_name", "ifsc_code", "address_line1",
                        "city", "state", "pincode", "phone", "opened_date"],
                       [(c, n, i, f"{rng.randrange(1, 200)} Main Road", city, st, pin,
                         f"{rng.randrange(7000000000, 9999999999)}",
                         date(2015, 1, 1) + timedelta(days=rng.randrange(0, 2500)))
                        for c, n, i, city, st, pin in BRANCHES])

        insert_batches(out, "employees",
                       ["employee_code", "branch_id", "full_name", "email",
                        "password_hash", "role", "is_active"],
                       employee_rows)

        insert_batches(out, "customers",
                       ["customer_code", "first_name", "last_name", "date_of_birth",
                        "gender", "email", "phone", "address_line1", "city", "state",
                        "pincode", "kyc_status", "kyc_verified_at", "status", "created_at"],
                       customer_rows)

        insert_batches(out, "accounts",
                       ["account_id", "account_number", "customer_id", "branch_id",
                        "account_type_id", "balance", "status", "opened_date", "closed_date"],
                       [(a["id"], a["number"], a["customer_id"], a["branch_id"],
                         a["type_id"], a["balance"], a["status"], a["opened"],
                         a["opened"] + timedelta(days=30) if a["status"] == "CLOSED" else None)
                        for a in accounts])

        insert_batches(out, "transfers",
                       ["transfer_ref", "from_account_id", "to_account_id", "amount",
                        "status", "description", "initiated_by_employee_id",
                        "initiated_at", "completed_at"],
                       transfer_rows)

        insert_batches(out, "transactions",
                       ["reference_no", "account_id", "txn_type", "amount",
                        "balance_after", "counterparty_account_id", "transfer_id",
                        "channel", "status", "description",
                        "performed_by_employee_id", "txn_date"],
                       sorted(txn_rows, key=lambda r: r[11]), batch=1000)

        insert_batches(out, "beneficiaries",
                       ["customer_id", "beneficiary_name", "beneficiary_account_number",
                        "beneficiary_ifsc", "nickname", "linked_account_id", "is_active"],
                       beneficiary_rows)

        out.write(f"""-- Advance the reference counters past everything the seed consumed, so the
-- first runtime CALL sp_deposit(...) cannot collide with a seeded reference.
UPDATE ref_sequences SET current_value = {txn_seq} WHERE seq_name = 'TXN';
UPDATE ref_sequences SET current_value = {trf_seq} WHERE seq_name = 'TRF';

COMMIT;
SET foreign_key_checks = 1;
SET unique_checks = 1;
SET autocommit = 1;

-- Integrity proof: this must return 0. If it does not, the ledger and the
-- stored balances disagree and the seed is wrong.
SELECT COUNT(*) AS balance_discrepancies FROM vw_account_balance_check
WHERE discrepancy <> 0;
""")

    print(f"Wrote {OUT.relative_to(ROOT)}")
    print(f"  branches      {len(BRANCHES):>7,}")
    print(f"  employees     {n_employees:>7,}")
    print(f"  customers     {len(customer_rows):>7,}")
    print(f"  accounts      {len(accounts):>7,}")
    print(f"  transfers     {len(transfer_rows):>7,}")
    print(f"  transactions  {len(txn_rows):>7,}")
    print(f"  beneficiaries {len(beneficiary_rows):>7,}")
    total = (len(BRANCHES) + n_employees + len(customer_rows) + len(accounts)
             + len(transfer_rows) + len(txn_rows) + len(beneficiary_rows))
    print(f"  TOTAL ROWS    {total:>7,}")
    print(f"  file size     {OUT.stat().st_size / 1_048_576:.1f} MB")


if __name__ == "__main__":
    main()
