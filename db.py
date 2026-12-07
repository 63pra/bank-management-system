import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

DB_NAME = os.getenv("DB_NAME", "bank_db")


def get_connection(use_db=True):
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=DB_NAME if use_db else None,
    )


def fetch_all(query, params=None):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(query, params)
    rows = cur.fetchall()
    conn.close()
    return rows


def fetch_one(query, params=None):
    rows = fetch_all(query, params)
    return rows[0] if rows else None


def execute(query, params=()):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(query, params)
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


TABLES = [
    """CREATE TABLE IF NOT EXISTS branches (
        branch_id INT AUTO_INCREMENT PRIMARY KEY,
        branch_name VARCHAR(100) NOT NULL,
        ifsc_code CHAR(11) NOT NULL UNIQUE,
        city VARCHAR(60) NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS account_types (
        type_id INT AUTO_INCREMENT PRIMARY KEY,
        type_name VARCHAR(20) NOT NULL UNIQUE,
        min_balance DECIMAL(15,2) NOT NULL,
        daily_limit DECIMAL(15,2) NOT NULL,
        interest_rate DECIMAL(5,2) NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS employees (
        employee_id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        email VARCHAR(120) NOT NULL UNIQUE,
        password VARCHAR(64) NOT NULL,
        role ENUM('TELLER','MANAGER','ADMIN') NOT NULL,
        branch_id INT NOT NULL,
        FOREIGN KEY (branch_id) REFERENCES branches(branch_id)
    )""",
    """CREATE TABLE IF NOT EXISTS customers (
        customer_id INT AUTO_INCREMENT PRIMARY KEY,
        first_name VARCHAR(60) NOT NULL,
        last_name VARCHAR(60) NOT NULL,
        dob DATE NOT NULL,
        email VARCHAR(120) NOT NULL UNIQUE,
        phone VARCHAR(15) NOT NULL UNIQUE,
        city VARCHAR(60) NOT NULL,
        kyc_status ENUM('PENDING','VERIFIED','REJECTED') DEFAULT 'PENDING',
        status ENUM('ACTIVE','INACTIVE') DEFAULT 'ACTIVE',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS accounts (
        account_id INT AUTO_INCREMENT PRIMARY KEY,
        account_number CHAR(12) NOT NULL UNIQUE,
        customer_id INT NOT NULL,
        branch_id INT NOT NULL,
        type_id INT NOT NULL,
        balance DECIMAL(15,2) NOT NULL DEFAULT 0,
        status ENUM('ACTIVE','FROZEN','DORMANT','CLOSED') DEFAULT 'ACTIVE',
        opened_date DATE NOT NULL,
        closed_date DATE NULL,
        CHECK (balance >= 0),
        FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
        FOREIGN KEY (branch_id) REFERENCES branches(branch_id),
        FOREIGN KEY (type_id) REFERENCES account_types(type_id)
    )""",
    """CREATE TABLE IF NOT EXISTS transactions (
        txn_id INT AUTO_INCREMENT PRIMARY KEY,
        reference_no VARCHAR(20) NOT NULL,
        account_id INT NOT NULL,
        txn_type ENUM('DEPOSIT','WITHDRAWAL','TRANSFER_IN','TRANSFER_OUT') NOT NULL,
        amount DECIMAL(15,2) NOT NULL,
        balance_after DECIMAL(15,2) NOT NULL,
        other_account_id INT NULL,
        channel ENUM('BRANCH','ATM','ONLINE','UPI') DEFAULT 'BRANCH',
        description VARCHAR(255),
        employee_id INT NULL,
        txn_date DATETIME DEFAULT CURRENT_TIMESTAMP,
        CHECK (amount > 0),
        FOREIGN KEY (account_id) REFERENCES accounts(account_id),
        INDEX (account_id, txn_date)
    )""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        log_id INT AUTO_INCREMENT PRIMARY KEY,
        employee_id INT,
        action VARCHAR(50),
        details VARCHAR(255),
        log_time DATETIME DEFAULT CURRENT_TIMESTAMP
    )""",
]


def create_tables():
    conn = get_connection(use_db=False)
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
    cur.execute(f"USE {DB_NAME}")
    for sql in TABLES:
        cur.execute(sql)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    create_tables()
    print("Tables created")
