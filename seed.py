import random
from datetime import date, datetime, timedelta
from decimal import Decimal

from faker import Faker

from bank import hash_password
from db import get_connection, create_tables

fake = Faker("en_IN")
random.seed(42)
Faker.seed(42)

BRANCHES = [
    ("Mumbai Main", "BMSB0000001", "Mumbai"),
    ("Delhi CP", "BMSB0000002", "Delhi"),
    ("Bengaluru MG Road", "BMSB0000003", "Bengaluru"),
    ("Pune FC Road", "BMSB0000004", "Pune"),
    ("Kolkata Park Street", "BMSB0000005", "Kolkata"),
]
ACCOUNT_TYPES = [
    ("SAVINGS", 1000, 50000, 3.5),
    ("CURRENT", 5000, 200000, 0),
    ("SALARY", 0, 100000, 3.0),
]
EMPLOYEES = [
    ("Admin User", "admin@bmsbank.com", "ADMIN"),
    ("Manager User", "manager@bmsbank.com", "MANAGER"),
    ("Teller User", "teller@bmsbank.com", "TELLER"),
]
NUM_CUSTOMERS = 300

create_tables()
conn = get_connection()
cur = conn.cursor()

for table in ["audit_log", "transactions", "accounts", "customers", "employees", "account_types", "branches"]:
    cur.execute(f"DELETE FROM {table}")
    cur.execute(f"ALTER TABLE {table} AUTO_INCREMENT = 1")

cur.executemany("INSERT INTO branches (branch_name, ifsc_code, city) VALUES (%s, %s, %s)", BRANCHES)
cur.executemany("INSERT INTO account_types (type_name, min_balance, daily_limit, interest_rate) VALUES (%s, %s, %s, %s)",
                ACCOUNT_TYPES)
cur.executemany("INSERT INTO employees (name, email, password, role, branch_id) VALUES (%s, %s, %s, %s, 1)",
                [(n, e, hash_password("Password@123"), r) for n, e, r in EMPLOYEES])

today = date.today()
customers = []
for i in range(NUM_CUSTOMERS):
    first, last = fake.first_name(), fake.last_name()
    customers.append((first, last, fake.date_of_birth(minimum_age=18, maximum_age=75),
                      f"{first.lower()}.{last.lower()}{i}@example.com", f"9{random.randint(100000000, 999999999)}",
                      random.choice(BRANCHES)[2], random.choices(["VERIFIED", "PENDING", "REJECTED"], [85, 12, 3])[0],
                      datetime.combine(today - timedelta(days=random.randint(0, 730)), datetime.min.time())))
cur.executemany("""INSERT INTO customers (first_name, last_name, dob, email, phone, city, kyc_status, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", customers)

accounts = []
account_numbers = set()
for customer_id, c in enumerate(customers, start=1):
    if c[6] != "VERIFIED":
        continue
    for _ in range(random.choice([1, 1, 2])):
        number = str(random.randint(10**11, 10**12 - 1))
        if number in account_numbers:
            continue
        account_numbers.add(number)
        type_id = random.choices([1, 2, 3], [60, 15, 25])[0]
        opened = max(c[7].date(), today - timedelta(days=365))
        accounts.append([number, customer_id, random.randint(1, 5), type_id, opened])
cur.executemany("""INSERT INTO accounts (account_number, customer_id, branch_id, type_id, opened_date)
                   VALUES (%s, %s, %s, %s, %s)""", accounts)

txns = []
balances = {}
for account_id, acc in enumerate(accounts, start=1):
    min_bal = ACCOUNT_TYPES[acc[3] - 1][1]
    day = acc[4]
    balance = Decimal(random.randint(min_bal + 5000, min_bal + 100000))
    txns.append((f"DEP{account_id:06d}{len(txns):06d}", account_id, "DEPOSIT", balance, balance,
                 "BRANCH", "Opening deposit", datetime.combine(day, datetime.min.time()) + timedelta(hours=10)))
    while True:
        day += timedelta(days=random.randint(3, 20))
        if day > today:
            break
        when = datetime.combine(day, datetime.min.time()) + timedelta(hours=random.randint(9, 18), minutes=random.randint(0, 59))
        amount = Decimal(random.randint(5, 300) * 100)
        if random.random() < 0.5:
            balance += amount
            txn_type = "DEPOSIT"
        elif balance - amount >= min_bal:
            balance -= amount
            txn_type = "WITHDRAWAL"
        else:
            continue
        txns.append((f"{txn_type[:3]}{account_id:06d}{len(txns):06d}", account_id, txn_type, amount, balance,
                     random.choice(["BRANCH", "ATM", "ONLINE", "UPI"]), None, when))
    balances[account_id] = balance

cur.executemany("""INSERT INTO transactions (reference_no, account_id, txn_type, amount, balance_after,
                   channel, description, txn_date) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", txns)
cur.executemany("UPDATE accounts SET balance = %s WHERE account_id = %s", [(b, a) for a, b in balances.items()])
conn.commit()
conn.close()

print(f"Added {len(customers)} customers, {len(accounts)} accounts, {len(txns)} transactions")
print("Login: admin@bmsbank.com / Password@123")
