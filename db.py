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


def execute(query, params=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(query, params)
    conn.commit()
    conn.close()
    return cur.lastrowid


TABLES = [
    """CREATE TABLE branches (
        branch_id INT AUTO_INCREMENT PRIMARY KEY,
        branch_name VARCHAR(100) NOT NULL,
        ifsc_code CHAR(11) NOT NULL UNIQUE
    )""",
    """CREATE TABLE account_types (
        type_id INT AUTO_INCREMENT PRIMARY KEY,
        type_name VARCHAR(20) NOT NULL UNIQUE,
        min_balance DECIMAL(15,2) NOT NULL,
        daily_limit DECIMAL(15,2) NOT NULL
    )""",
    """CREATE TABLE employees (
        employee_id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        email VARCHAR(120) NOT NULL UNIQUE,
        password CHAR(64) NOT NULL,
        role ENUM('TELLER','MANAGER','ADMIN') NOT NULL
    )""",
    """CREATE TABLE customers (
        customer_id INT AUTO_INCREMENT PRIMARY KEY,
        first_name VARCHAR(60) NOT NULL,
        last_name VARCHAR(60) NOT NULL,
        dob DATE NOT NULL,
        email VARCHAR(120) NOT NULL UNIQUE,
        phone CHAR(10) NOT NULL UNIQUE,
        city VARCHAR(60) NOT NULL,
        kyc_status ENUM('PENDING','VERIFIED','REJECTED') DEFAULT 'PENDING',
        status ENUM('ACTIVE','INACTIVE') DEFAULT 'ACTIVE',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE accounts (
        account_id INT AUTO_INCREMENT PRIMARY KEY,
        account_number CHAR(12) NOT NULL UNIQUE,
        customer_id INT NOT NULL,
        branch_id INT NOT NULL,
        type_id INT NOT NULL,
        balance DECIMAL(15,2) NOT NULL DEFAULT 0,
        status ENUM('ACTIVE','FROZEN','DORMANT','CLOSED') DEFAULT 'ACTIVE',
        opened_date DATE NOT NULL,
        CHECK (balance >= 0),
        FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
        FOREIGN KEY (branch_id) REFERENCES branches(branch_id),
        FOREIGN KEY (type_id) REFERENCES account_types(type_id)
    )""",
    """CREATE TABLE transactions (
        txn_id INT AUTO_INCREMENT PRIMARY KEY,
        reference_no VARCHAR(20) NOT NULL,
        account_id INT NOT NULL,
        txn_type ENUM('DEPOSIT','WITHDRAWAL','TRANSFER_IN','TRANSFER_OUT') NOT NULL,
        amount DECIMAL(15,2) NOT NULL,
        balance_after DECIMAL(15,2) NOT NULL,
        channel ENUM('BRANCH','ATM','ONLINE','UPI') DEFAULT 'BRANCH',
        description VARCHAR(255),
        txn_date DATETIME DEFAULT CURRENT_TIMESTAMP,
        CHECK (amount > 0),
        FOREIGN KEY (account_id) REFERENCES accounts(account_id),
        INDEX (account_id, txn_date)
    )""",
    """CREATE TABLE audit_log (
        log_id INT AUTO_INCREMENT PRIMARY KEY,
        employee_id INT,
        action VARCHAR(100),
        log_time DATETIME DEFAULT CURRENT_TIMESTAMP
    )""",
]


def create_database():
    conn = get_connection(use_db=False)
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS {DB_NAME}")
    cur.execute(f"CREATE DATABASE {DB_NAME}")
    cur.execute(f"USE {DB_NAME}")
    for sql in TABLES:
        cur.execute(sql)
    conn.close()
