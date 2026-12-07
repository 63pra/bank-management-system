import random
from datetime import date, datetime, timedelta

from faker import Faker

from bank import hash_password
from db import get_connection, create_database

fake = Faker("en_IN")
random.seed(42)
Faker.seed(42)

BRANCHES = [("Mumbai Main", "BMSB0000001"), ("Delhi CP", "BMSB0000002"), ("Bengaluru MG Road", "BMSB0000003"),
            ("Pune FC Road", "BMSB0000004"), ("Kolkata Park Street", "BMSB0000005")]
ACCOUNT_TYPES = [("SAVINGS", 1000, 50000), ("CURRENT", 5000, 200000), ("SALARY", 0, 100000)]
EMPLOYEES = [("Admin User", "admin@bmsbank.com", "ADMIN"), ("Manager User", "manager@bmsbank.com", "MANAGER"),
             ("Teller User", "teller@bmsbank.com", "TELLER")]

create_database()
conn = get_connection()
cur = conn.cursor()
cur.executemany("INSERT INTO branches (branch_name, ifsc_code) VALUES (%s, %s)", BRANCHES)
cur.executemany("INSERT INTO account_types (type_name, min_balance, daily_limit) VALUES (%s, %s, %s)", ACCOUNT_TYPES)
cur.executemany("INSERT INTO employees (name, email, password, role) VALUES (%s, %s, %s, %s)",
                [(name, email, hash_password("Password@123"), role) for name, email, role in EMPLOYEES])

today = date.today()
customers, accounts, txns = [], [], []

for i in range(300):
    first, last = fake.first_name(), fake.last_name()
    kyc = random.choices(["VERIFIED", "PENDING", "REJECTED"], [85, 12, 3])[0]
    joined = today - timedelta(days=random.randint(0, 730))
    customers.append((first, last, fake.date_of_birth(minimum_age=18, maximum_age=75),
                      f"{first.lower()}.{last.lower()}{i}@example.com", f"9{random.randint(10**8, 10**9 - 1)}",
                      fake.city(), kyc, joined))
    if kyc == "VERIFIED":
        for _ in range(random.choice([1, 1, 2])):
            accounts.append((str(random.randint(10**11, 10**12 - 1)), i + 1, random.randint(1, 5),
                             random.choices([1, 2, 3], [60, 15, 25])[0], max(joined, today - timedelta(days=365))))

cur.executemany("INSERT INTO customers (first_name, last_name, dob, email, phone, city, kyc_status, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", customers)
cur.executemany("INSERT INTO accounts (account_number, customer_id, branch_id, type_id, opened_date) "
                "VALUES (%s, %s, %s, %s, %s)", accounts)

# random deposits and withdrawals for every account, balance never goes below minimum
for account_id, acc in enumerate(accounts, start=1):
    min_balance = ACCOUNT_TYPES[acc[3] - 1][1]
    day, balance, txn_type, amount = acc[4], 0, "DEPOSIT", random.randint(min_balance + 5000, min_balance + 100000)
    while day <= today:
        if txn_type == "DEPOSIT" or balance - amount >= min_balance:
            balance += amount if txn_type == "DEPOSIT" else -amount
            when = datetime.combine(day, datetime.min.time()) + timedelta(minutes=random.randint(540, 1080))
            txns.append((f"TXN{len(txns):09d}", account_id, txn_type, amount, balance,
                         random.choice(["BRANCH", "ATM", "ONLINE", "UPI"]), when))
        day += timedelta(days=random.randint(3, 20))
        txn_type, amount = random.choice(["DEPOSIT", "WITHDRAWAL"]), random.randint(5, 300) * 100
    cur.execute("UPDATE accounts SET balance = %s WHERE account_id = %s", (balance, account_id))

cur.executemany("INSERT INTO transactions (reference_no, account_id, txn_type, amount, balance_after, channel, txn_date) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)", txns)
conn.commit()
conn.close()
print(f"Added {len(customers)} customers, {len(accounts)} accounts, {len(txns)} transactions")
