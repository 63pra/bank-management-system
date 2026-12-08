import hashlib
import random
from datetime import date, datetime
from decimal import Decimal

from db import get_connection, fetch_all, fetch_one, execute


class BankError(Exception):
    pass


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def log(user, action):
    execute("INSERT INTO audit_log (employee_id, action) VALUES (%s, %s)", (user["employee_id"], action))


def need_role(user, *roles):
    if user["role"] not in roles:
        raise BankError(f"Only {' / '.join(roles)} can do this")


def find(query, params, error):
    row = fetch_one(query, params)
    if not row:
        raise BankError(error)
    return row


def search(query, filters, order):
    # filters = {"column = %s": value}, empty values are skipped
    params = [value for value in filters.values() if value]
    for condition, value in filters.items():
        if value:
            query += " AND " + condition
    return fetch_all(query + order, params)


def login(email, password):
    return find("SELECT * FROM employees WHERE email = %s AND password = %s",
                (email.strip().lower(), hash_password(password)), "Wrong email or password")


def get_customers(text="", kyc=None, status=None):
    return search("""SELECT c.*, COUNT(a.account_id) AS accounts
                     FROM customers c LEFT JOIN accounts a ON a.customer_id = c.customer_id WHERE 1 = 1""",
                  {"CONCAT(c.first_name, ' ', c.last_name, c.phone, c.email) LIKE %s": f"%{text}%",
                   "c.kyc_status = %s": kyc, "c.status = %s": status},
                  " GROUP BY c.customer_id ORDER BY c.customer_id DESC")


def get_customer(customer_id):
    return find("SELECT * FROM customers WHERE customer_id = %s", (customer_id,), "Customer not found")


def check_contact(email, phone, customer_id=0):
    if "@" not in email:
        raise BankError("Invalid email")
    if not phone.isdigit() or len(phone) != 10:
        raise BankError("Phone number must be 10 digits")
    if fetch_one("SELECT 1 FROM customers WHERE (email = %s OR phone = %s) AND customer_id <> %s",
                 (email, phone, customer_id)):
        raise BankError("Another customer has this email or phone")


def add_customer(data, user):
    if not data["first_name"] or not data["last_name"]:
        raise BankError("Name is required")
    if (date.today() - data["dob"]).days < 18 * 365:
        raise BankError("Customer must be at least 18 years old")
    check_contact(data["email"], data["phone"])
    new_id = execute("INSERT INTO customers (first_name, last_name, dob, email, phone, city) "
                     "VALUES (%(first_name)s, %(last_name)s, %(dob)s, %(email)s, %(phone)s, %(city)s)", data)
    log(user, f"Added customer {new_id}")
    return new_id


def update_customer(customer_id, email, phone, city, user):
    check_contact(email, phone, customer_id)
    execute("UPDATE customers SET email = %s, phone = %s, city = %s WHERE customer_id = %s",
            (email, phone, city, customer_id))
    log(user, f"Updated customer {customer_id}")


def set_customer_status(customer_id, column, value, user):
    # column is "kyc_status" or "status"
    need_role(user, "MANAGER", "ADMIN")
    execute(f"UPDATE customers SET {column} = %s WHERE customer_id = %s", (value, customer_id))
    log(user, f"Customer {customer_id} {column} set to {value}")


def delete_customer(customer_id, user):
    need_role(user, "ADMIN")
    if fetch_one("SELECT 1 FROM accounts WHERE customer_id = %s", (customer_id,)):
        raise BankError("Customer has accounts. Deactivate the customer instead")
    execute("DELETE FROM customers WHERE customer_id = %s", (customer_id,))
    log(user, f"Deleted customer {customer_id}")


ACCOUNT_QUERY = """SELECT a.account_number, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
                          t.type_name, b.branch_name, a.balance, a.status, a.opened_date
                   FROM accounts a JOIN account_types t ON t.type_id = a.type_id
                   JOIN branches b ON b.branch_id = a.branch_id
                   JOIN customers c ON c.customer_id = a.customer_id WHERE 1 = 1"""


def get_accounts(text="", status=None, type_name=None, customer_id=None):
    return search(ACCOUNT_QUERY, {"CONCAT(a.account_number, c.first_name, ' ', c.last_name) LIKE %s": f"%{text}%",
                                  "a.status = %s": status, "t.type_name = %s": type_name,
                                  "a.customer_id = %s": customer_id}, " ORDER BY a.account_id DESC")


def get_account(number):
    return find(ACCOUNT_QUERY + " AND a.account_number = %s", (number,), "Account not found")


def open_account(customer_id, branch_id, type_name, first_deposit, user):
    customer = get_customer(customer_id)
    if customer["status"] != "ACTIVE" or customer["kyc_status"] != "VERIFIED":
        raise BankError("Customer must be active and KYC verified")
    acc_type = fetch_one("SELECT * FROM account_types WHERE type_name = %s", (type_name,))
    if first_deposit < acc_type["min_balance"]:
        raise BankError(f"Minimum opening deposit for {type_name} is {acc_type['min_balance']}")
    number = str(random.randint(10**11, 10**12 - 1))
    execute("INSERT INTO accounts (account_number, customer_id, branch_id, type_id, opened_date) "
            "VALUES (%s, %s, %s, %s, CURDATE())", (number, customer_id, branch_id, acc_type["type_id"]))
    log(user, f"Opened account {number}")
    if first_deposit > 0:
        move_money(user, first_deposit, to_acc=number, desc="Opening deposit")
    return number


def change_account_status(number, status, user):
    need_role(user, "MANAGER", "ADMIN")
    account = get_account(number)
    if account["status"] == "CLOSED":
        raise BankError("Account is closed")
    if status == "CLOSED" and account["balance"] > 0:
        raise BankError("Withdraw the full balance before closing the account")
    execute("UPDATE accounts SET status = %s WHERE account_number = %s", (status, number))
    log(user, f"Account {number} set to {status}")


def lock_account(cur, number):
    # FOR UPDATE locks the row so two transactions can't change the same balance at the same time
    cur.execute("SELECT account_id, balance, status, type_id FROM accounts WHERE account_number = %s FOR UPDATE",
                (number,))
    account = cur.fetchone()
    if not account:
        raise BankError(f"Account {number} not found")
    if account["status"] != "ACTIVE":
        raise BankError(f"Account {number} is {account['status']}")
    cur.execute("SELECT min_balance, daily_limit FROM account_types WHERE type_id = %s", (account["type_id"],))
    account.update(cur.fetchone())
    return account


def save_txn(cur, ref, account, txn_type, amount, balance, channel, desc):
    cur.execute("INSERT INTO transactions (reference_no, account_id, txn_type, amount, balance_after, channel, "
                "description) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (ref, account["account_id"], txn_type, amount, balance, channel, desc))
    cur.execute("UPDATE accounts SET balance = %s WHERE account_id = %s", (balance, account["account_id"]))


def move_money(user, amount, from_acc=None, to_acc=None, channel="BRANCH", desc=""):
    # only from_acc = withdrawal, only to_acc = deposit, both = transfer
    amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    if amount <= 0:
        raise BankError("Amount must be greater than 0")
    if from_acc and from_acc == to_acc:
        raise BankError("Both accounts are same")
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        conn.start_transaction()
        # lock in sorted order so two opposite transfers don't deadlock
        accounts = {n: lock_account(cur, n) for n in sorted(filter(None, [from_acc, to_acc]))}
        ref = "TXN" + datetime.now().strftime("%y%m%d%H%M%S") + str(random.randint(100, 999))
        if from_acc:
            acc = accounts[from_acc]
            balance = acc["balance"] - amount
            if balance < acc["min_balance"]:
                raise BankError(f"Insufficient balance (minimum balance {acc['min_balance']} must remain)")
            cur.execute("SELECT COALESCE(SUM(amount), 0) AS total FROM transactions WHERE account_id = %s "
                        "AND txn_type IN ('WITHDRAWAL', 'TRANSFER_OUT') AND DATE(txn_date) = CURDATE()",
                        (acc["account_id"],))
            if cur.fetchone()["total"] + amount > acc["daily_limit"]:
                raise BankError(f"Daily limit of {acc['daily_limit']} exceeded")
            save_txn(cur, ref, acc, "TRANSFER_OUT" if to_acc else "WITHDRAWAL", amount, balance, channel, desc)
        if to_acc:
            acc = accounts[to_acc]
            balance = acc["balance"] + amount
            save_txn(cur, ref, acc, "TRANSFER_IN" if from_acc else "DEPOSIT", amount, balance, channel, desc)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    log(user, f"Transaction {ref}")
    return ref, balance


def get_transactions(number=None, txn_type=None, from_date=None, to_date=None, reference=None, limit=500):
    return search("""SELECT t.txn_date, t.reference_no, a.account_number, t.txn_type, t.amount,
                            t.balance_after, t.channel, t.description
                     FROM transactions t JOIN accounts a ON a.account_id = t.account_id WHERE 1 = 1""",
                  {"a.account_number = %s": number, "t.txn_type = %s": txn_type, "t.txn_date >= %s": from_date,
                   "t.txn_date < DATE_ADD(%s, INTERVAL 1 DAY)": to_date, "t.reference_no = %s": reference},
                  f" ORDER BY t.txn_date DESC, t.txn_id DESC LIMIT {int(limit)}")


def dashboard_numbers():
    return fetch_one("""SELECT (SELECT COUNT(*) FROM customers WHERE status = 'ACTIVE') AS customers,
        (SELECT COUNT(*) FROM accounts WHERE status <> 'CLOSED') AS accounts,
        (SELECT SUM(balance) FROM accounts) AS total_balance,
        (SELECT COUNT(*) FROM transactions WHERE DATE(txn_date) = CURDATE()) AS today_txns,
        (SELECT COUNT(*) FROM customers WHERE kyc_status = 'PENDING') AS pending_kyc""")


REPORTS = {
    "Monthly money in vs money out": """SELECT DATE_FORMAT(txn_date, '%Y-%m') AS month,
        SUM(IF(txn_type IN ('DEPOSIT','TRANSFER_IN'), amount, 0)) AS money_in,
        SUM(IF(txn_type IN ('WITHDRAWAL','TRANSFER_OUT'), amount, 0)) AS money_out
        FROM transactions WHERE txn_date >= DATE_SUB(CURDATE(), INTERVAL 12 MONTH) GROUP BY month ORDER BY month""",
    "Accounts by type": """SELECT t.type_name, COUNT(*) AS accounts, SUM(a.balance) AS total_balance
        FROM accounts a JOIN account_types t ON t.type_id = a.type_id GROUP BY t.type_name""",
    "Top 10 customers by balance": """SELECT CONCAT(c.first_name, ' ', c.last_name) AS customer,
        SUM(a.balance) AS total_balance FROM customers c JOIN accounts a ON a.customer_id = c.customer_id
        GROUP BY c.customer_id ORDER BY total_balance DESC LIMIT 10""",
    "Branch wise balance": """SELECT b.branch_name, COUNT(a.account_id) AS accounts, SUM(a.balance) AS total_balance
        FROM branches b LEFT JOIN accounts a ON a.branch_id = b.branch_id GROUP BY b.branch_id""",
    "Transaction type summary": """SELECT txn_type, COUNT(*) AS count, SUM(amount) AS total
        FROM transactions GROUP BY txn_type""",
    "New customers per month": """SELECT DATE_FORMAT(created_at, '%Y-%m') AS month, COUNT(*) AS new_customers
        FROM customers GROUP BY month ORDER BY month DESC LIMIT 12""",
    "Accounts with no withdrawals": """SELECT account_number, balance FROM accounts WHERE account_id NOT IN
        (SELECT account_id FROM transactions WHERE txn_type IN ('WITHDRAWAL','TRANSFER_OUT')) ORDER BY balance DESC""",
    "Most active accounts (last 30 days)": """SELECT a.account_number, COUNT(*) AS transactions
        FROM transactions t JOIN accounts a ON a.account_id = t.account_id
        WHERE t.txn_date >= DATE_SUB(NOW(), INTERVAL 30 DAY) GROUP BY a.account_id ORDER BY transactions DESC LIMIT 10""",
    "KYC status": "SELECT kyc_status, COUNT(*) AS customers FROM customers GROUP BY kyc_status",
    "Audit log": "SELECT log_time, employee_id, action FROM audit_log ORDER BY log_id DESC LIMIT 100",
}
