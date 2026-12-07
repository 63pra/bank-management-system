import hashlib
import random
from datetime import date, datetime
from decimal import Decimal

from db import get_connection, fetch_all, fetch_one, execute


class BankError(Exception):
    pass


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def log(employee_id, action, details):
    execute("INSERT INTO audit_log (employee_id, action, details) VALUES (%s, %s, %s)",
            (employee_id, action, details))


def make_reference(prefix):
    return prefix + datetime.now().strftime("%y%m%d%H%M%S") + str(random.randint(100, 999))


# ---------------- login ----------------

def login(email, password):
    user = fetch_one("SELECT * FROM employees WHERE email = %s AND password = %s",
                     (email.strip().lower(), hash_password(password)))
    if not user:
        raise BankError("Wrong email or password")
    return user


# ---------------- customers ----------------

def get_customers(search="", kyc=None, status=None):
    query = """SELECT c.*, COUNT(a.account_id) AS accounts
               FROM customers c LEFT JOIN accounts a ON a.customer_id = c.customer_id
               WHERE (c.first_name LIKE %s OR c.last_name LIKE %s OR c.phone LIKE %s OR c.email LIKE %s)"""
    s = f"%{search}%"
    params = [s, s, s, s]
    if kyc:
        query += " AND c.kyc_status = %s"
        params.append(kyc)
    if status:
        query += " AND c.status = %s"
        params.append(status)
    query += " GROUP BY c.customer_id ORDER BY c.customer_id DESC"
    return fetch_all(query, params)


def get_customer(customer_id):
    customer = fetch_one("SELECT * FROM customers WHERE customer_id = %s", (customer_id,))
    if not customer:
        raise BankError("Customer not found")
    return customer


def add_customer(data, user):
    if not data["first_name"] or not data["last_name"]:
        raise BankError("Name is required")
    if "@" not in data["email"]:
        raise BankError("Invalid email")
    if not data["phone"].isdigit() or len(data["phone"]) != 10:
        raise BankError("Phone number must be 10 digits")
    age = (date.today() - data["dob"]).days // 365
    if age < 18:
        raise BankError("Customer must be at least 18 years old")
    if fetch_one("SELECT 1 FROM customers WHERE email = %s OR phone = %s", (data["email"], data["phone"])):
        raise BankError("Customer with this email or phone already exists")

    new_id = execute("""INSERT INTO customers (first_name, last_name, dob, email, phone, city)
                        VALUES (%s, %s, %s, %s, %s, %s)""",
                     (data["first_name"], data["last_name"], data["dob"],
                      data["email"].lower(), data["phone"], data["city"]))
    log(user["employee_id"], "ADD_CUSTOMER", f"customer {new_id}")
    return new_id


def update_customer(customer_id, data, user):
    execute("UPDATE customers SET email = %s, phone = %s, city = %s WHERE customer_id = %s",
            (data["email"], data["phone"], data["city"], customer_id))
    log(user["employee_id"], "UPDATE_CUSTOMER", f"customer {customer_id}")


def set_kyc(customer_id, kyc_status, user):
    if user["role"] == "TELLER":
        raise BankError("Only manager or admin can change KYC")
    execute("UPDATE customers SET kyc_status = %s WHERE customer_id = %s", (kyc_status, customer_id))
    log(user["employee_id"], "KYC", f"customer {customer_id} -> {kyc_status}")


def deactivate_customer(customer_id, user):
    if user["role"] == "TELLER":
        raise BankError("Only manager or admin can deactivate a customer")
    execute("UPDATE customers SET status = 'INACTIVE' WHERE customer_id = %s", (customer_id,))
    log(user["employee_id"], "DEACTIVATE_CUSTOMER", f"customer {customer_id}")


def delete_customer(customer_id, user):
    if user["role"] != "ADMIN":
        raise BankError("Only admin can delete a customer")
    if fetch_one("SELECT 1 FROM accounts WHERE customer_id = %s", (customer_id,)):
        raise BankError("Customer has accounts. Close them or deactivate the customer instead")
    execute("DELETE FROM customers WHERE customer_id = %s", (customer_id,))
    log(user["employee_id"], "DELETE_CUSTOMER", f"customer {customer_id}")


# ---------------- accounts ----------------

ACCOUNT_QUERY = """SELECT a.*, t.type_name, t.min_balance, t.daily_limit, b.branch_name,
                          CONCAT(c.first_name, ' ', c.last_name) AS customer_name
                   FROM accounts a
                   JOIN account_types t ON t.type_id = a.type_id
                   JOIN branches b ON b.branch_id = a.branch_id
                   JOIN customers c ON c.customer_id = a.customer_id"""


def get_accounts(search="", status=None, type_name=None, customer_id=None):
    query = ACCOUNT_QUERY + " WHERE (a.account_number LIKE %s OR CONCAT(c.first_name, ' ', c.last_name) LIKE %s)"
    params = [f"%{search}%", f"%{search}%"]
    if status:
        query += " AND a.status = %s"
        params.append(status)
    if type_name:
        query += " AND t.type_name = %s"
        params.append(type_name)
    if customer_id:
        query += " AND a.customer_id = %s"
        params.append(customer_id)
    return fetch_all(query + " ORDER BY a.account_id DESC", params)


def get_account(account_number):
    account = fetch_one(ACCOUNT_QUERY + " WHERE a.account_number = %s", (account_number,))
    if not account:
        raise BankError("Account not found")
    return account


def open_account(customer_id, branch_id, type_name, first_deposit, user):
    customer = get_customer(customer_id)
    if customer["status"] != "ACTIVE":
        raise BankError("Customer is not active")
    if customer["kyc_status"] != "VERIFIED":
        raise BankError("KYC must be verified before opening an account")

    acc_type = fetch_one("SELECT * FROM account_types WHERE type_name = %s", (type_name,))
    if Decimal(str(first_deposit)) < acc_type["min_balance"]:
        raise BankError(f"Minimum opening deposit for {type_name} is {acc_type['min_balance']}")

    while True:
        number = str(random.randint(10**11, 10**12 - 1))
        if not fetch_one("SELECT 1 FROM accounts WHERE account_number = %s", (number,)):
            break

    execute("""INSERT INTO accounts (account_number, customer_id, branch_id, type_id, opened_date)
               VALUES (%s, %s, %s, %s, CURDATE())""",
            (number, customer_id, branch_id, acc_type["type_id"]))
    log(user["employee_id"], "OPEN_ACCOUNT", number)
    if first_deposit > 0:
        deposit(number, first_deposit, "BRANCH", "Opening deposit", user)
    return number


def change_account_status(account_number, status, user):
    if user["role"] == "TELLER":
        raise BankError("Only manager or admin can change account status")
    account = get_account(account_number)
    if account["status"] == "CLOSED":
        raise BankError("Closed account cannot be changed")
    execute("UPDATE accounts SET status = %s WHERE account_number = %s", (status, account_number))
    log(user["employee_id"], "ACCOUNT_STATUS", f"{account_number} -> {status}")


def close_account(account_number, user):
    if user["role"] == "TELLER":
        raise BankError("Only manager or admin can close an account")
    account = get_account(account_number)
    if account["status"] == "CLOSED":
        raise BankError("Account is already closed")
    if account["balance"] > 0:
        raise BankError("Withdraw the full balance before closing the account")
    execute("UPDATE accounts SET status = 'CLOSED', closed_date = CURDATE() WHERE account_number = %s",
            (account_number,))
    log(user["employee_id"], "CLOSE_ACCOUNT", account_number)


# ---------------- transactions ----------------

def check_amount(amount):
    amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    if amount <= 0:
        raise BankError("Amount must be greater than 0")
    if amount > 10000000:
        raise BankError("Amount is too large")
    return amount


def lock_account(cur, account_number):
    # FOR UPDATE locks the row so two transactions can't change the balance at the same time
    cur.execute("""SELECT a.account_id, a.balance, a.status, t.min_balance, t.daily_limit
                   FROM accounts a JOIN account_types t ON t.type_id = a.type_id
                   WHERE a.account_number = %s FOR UPDATE""", (account_number,))
    account = cur.fetchone()
    if not account:
        raise BankError(f"Account {account_number} not found")
    if account["status"] != "ACTIVE":
        raise BankError(f"Account {account_number} is {account['status']}")
    return account


def check_withdraw_rules(cur, account, amount):
    if account["balance"] - amount < account["min_balance"]:
        raise BankError(f"Insufficient balance (minimum balance {account['min_balance']} must remain)")
    cur.execute("""SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
                   WHERE account_id = %s AND txn_type IN ('WITHDRAWAL', 'TRANSFER_OUT')
                   AND DATE(txn_date) = CURDATE()""", (account["account_id"],))
    if cur.fetchone()["total"] + amount > account["daily_limit"]:
        raise BankError(f"Daily limit of {account['daily_limit']} exceeded")


def add_txn(cur, ref, account_id, txn_type, amount, balance, channel, desc, user, other=None):
    cur.execute("""INSERT INTO transactions (reference_no, account_id, txn_type, amount, balance_after,
                   other_account_id, channel, description, employee_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (ref, account_id, txn_type, amount, balance, other, channel, desc, user["employee_id"]))
    cur.execute("UPDATE accounts SET balance = %s WHERE account_id = %s", (balance, account_id))


def deposit(account_number, amount, channel, desc, user):
    return cash_transaction("DEPOSIT", account_number, amount, channel, desc, user)


def withdraw(account_number, amount, channel, desc, user):
    return cash_transaction("WITHDRAWAL", account_number, amount, channel, desc, user)


def cash_transaction(txn_type, account_number, amount, channel, desc, user):
    amount = check_amount(amount)
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        conn.start_transaction()
        account = lock_account(cur, account_number)
        if txn_type == "WITHDRAWAL":
            check_withdraw_rules(cur, account, amount)
            new_balance = account["balance"] - amount
        else:
            new_balance = account["balance"] + amount
        ref = make_reference("DEP" if txn_type == "DEPOSIT" else "WDL")
        add_txn(cur, ref, account["account_id"], txn_type, amount, new_balance, channel, desc, user)
        conn.commit()
        return ref, new_balance
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def transfer(from_number, to_number, amount, desc, user):
    amount = check_amount(amount)
    if from_number == to_number:
        raise BankError("Both accounts are same")
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        conn.start_transaction()
        # lock in the same order every time so two opposite transfers don't deadlock
        first, second = sorted([from_number, to_number])
        accounts = {first: lock_account(cur, first), second: lock_account(cur, second)}
        sender, receiver = accounts[from_number], accounts[to_number]

        check_withdraw_rules(cur, sender, amount)
        ref = make_reference("TRF")
        add_txn(cur, ref, sender["account_id"], "TRANSFER_OUT", amount, sender["balance"] - amount,
                "ONLINE", desc, user, receiver["account_id"])
        add_txn(cur, ref, receiver["account_id"], "TRANSFER_IN", amount, receiver["balance"] + amount,
                "ONLINE", desc, user, sender["account_id"])
        conn.commit()
        return ref
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_transactions(account_number=None, txn_type=None, from_date=None, to_date=None, reference=None, limit=500):
    query = """SELECT t.txn_date, t.reference_no, a.account_number, t.txn_type, t.amount,
                      t.balance_after, t.channel, t.description
               FROM transactions t JOIN accounts a ON a.account_id = t.account_id WHERE 1=1"""
    params = []
    if account_number:
        query += " AND a.account_number = %s"
        params.append(account_number)
    if txn_type:
        query += " AND t.txn_type = %s"
        params.append(txn_type)
    if from_date:
        query += " AND t.txn_date >= %s"
        params.append(from_date)
    if to_date:
        query += " AND t.txn_date < DATE_ADD(%s, INTERVAL 1 DAY)"
        params.append(to_date)
    if reference:
        query += " AND t.reference_no = %s"
        params.append(reference.strip().upper())
    query += " ORDER BY t.txn_date DESC, t.txn_id DESC LIMIT %s"
    params.append(limit)
    return fetch_all(query, params)


# ---------------- reports ----------------

def dashboard_numbers():
    return fetch_one("""SELECT
        (SELECT COUNT(*) FROM customers WHERE status = 'ACTIVE') AS customers,
        (SELECT COUNT(*) FROM accounts WHERE status <> 'CLOSED') AS accounts,
        (SELECT COALESCE(SUM(balance), 0) FROM accounts) AS total_balance,
        (SELECT COUNT(*) FROM transactions WHERE DATE(txn_date) = CURDATE()) AS today_txns,
        (SELECT COUNT(*) FROM customers WHERE kyc_status = 'PENDING') AS pending_kyc""")


REPORTS = {
    "Monthly deposits vs withdrawals": """
        SELECT DATE_FORMAT(txn_date, '%Y-%m') AS month,
               SUM(CASE WHEN txn_type IN ('DEPOSIT','TRANSFER_IN') THEN amount ELSE 0 END) AS money_in,
               SUM(CASE WHEN txn_type IN ('WITHDRAWAL','TRANSFER_OUT') THEN amount ELSE 0 END) AS money_out
        FROM transactions
        WHERE txn_date >= DATE_SUB(CURDATE(), INTERVAL 12 MONTH)
        GROUP BY month ORDER BY month""",
    "Top 10 customers by balance": """
        SELECT CONCAT(c.first_name, ' ', c.last_name) AS customer, COUNT(a.account_id) AS accounts,
               SUM(a.balance) AS total_balance
        FROM customers c JOIN accounts a ON a.customer_id = c.customer_id
        GROUP BY c.customer_id ORDER BY total_balance DESC LIMIT 10""",
    "Top 10 accounts by balance": """
        SELECT a.account_number, CONCAT(c.first_name, ' ', c.last_name) AS customer, a.balance
        FROM accounts a JOIN customers c ON c.customer_id = a.customer_id
        ORDER BY a.balance DESC LIMIT 10""",
    "Branch performance": """
        SELECT b.branch_name, COUNT(DISTINCT a.account_id) AS accounts,
               COALESCE(SUM(a.balance), 0) AS total_balance
        FROM branches b LEFT JOIN accounts a ON a.branch_id = b.branch_id
        GROUP BY b.branch_id ORDER BY total_balance DESC""",
    "Account type distribution": """
        SELECT t.type_name, COUNT(*) AS accounts, SUM(a.balance) AS total_balance,
               ROUND(AVG(a.balance), 2) AS avg_balance
        FROM accounts a JOIN account_types t ON t.type_id = a.type_id GROUP BY t.type_name""",
    "Transaction type summary": """
        SELECT txn_type, COUNT(*) AS count, SUM(amount) AS total, ROUND(AVG(amount), 2) AS average
        FROM transactions GROUP BY txn_type""",
    "New customers per month": """
        SELECT DATE_FORMAT(created_at, '%Y-%m') AS month, COUNT(*) AS new_customers
        FROM customers GROUP BY month ORDER BY month DESC LIMIT 12""",
    "Customers who never withdrew": """
        SELECT CONCAT(c.first_name, ' ', c.last_name) AS customer, a.account_number, a.balance
        FROM accounts a JOIN customers c ON c.customer_id = a.customer_id
        WHERE a.account_id NOT IN (SELECT account_id FROM transactions
                                   WHERE txn_type IN ('WITHDRAWAL','TRANSFER_OUT'))
        ORDER BY a.balance DESC""",
    "Most active accounts (last 30 days)": """
        SELECT a.account_number, COUNT(*) AS transactions, SUM(t.amount) AS total_amount
        FROM transactions t JOIN accounts a ON a.account_id = t.account_id
        WHERE t.txn_date >= DATE_SUB(NOW(), INTERVAL 30 DAY)
        GROUP BY a.account_id ORDER BY transactions DESC LIMIT 10""",
    "KYC status": "SELECT kyc_status, COUNT(*) AS customers FROM customers GROUP BY kyc_status",
}


def run_report(name):
    return fetch_all(REPORTS[name])
