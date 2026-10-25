"""The only module in the application that opens a cursor.

Everything else calls query() / query_one() / execute() / call_proc() or uses
the transaction() context manager. Concentrating cursor handling here is what
makes "every statement is parameterised" a property you can *check* by reading
one file, instead of a claim you have to take on trust.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Any, Iterator, Sequence

import mysql.connector
from mysql.connector import pooling

from app.utils.errors import (
    BusinessRuleError,
    DatabaseError,
    NotFoundError,
    ValidationError,
)

log = logging.getLogger(__name__)

_pool: pooling.MySQLConnectionPool | None = None


def init_pool(config) -> None:
    """Build the connection pool once, at application start."""
    global _pool
    _pool = pooling.MySQLConnectionPool(
        pool_name="bank_pool",
        pool_size=config.DB_POOL_SIZE,
        pool_reset_session=True,
        host=config.DB_HOST,
        port=config.DB_PORT,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
        database=config.DB_NAME,
        charset="utf8mb4",
        collation="utf8mb4_0900_ai_ci",
        autocommit=True,          # the stored procedures own their transactions
        time_zone="+00:00",
    )
    log.info("MySQL pool ready: %s@%s/%s",
             config.DB_USER, config.DB_HOST, config.DB_NAME)


# How long a request will wait for a free pooled connection before giving up.
# mysql-connector's get_connection() does NOT block -- it raises PoolError the
# instant the pool is empty. That surfaced as intermittent 500s the first time
# the reports page loaded, because it fires eight parallel fetches and the pool
# held five connections. Raising the pool size alone only moves the cliff; the
# real fix is to make callers queue briefly instead of failing, which is what
# most pool implementations do by default.
_ACQUIRE_TIMEOUT_S = 5.0
_ACQUIRE_BACKOFF_S = 0.02


@contextmanager
def get_connection() -> Iterator[Any]:
    if _pool is None:
        raise DatabaseError("Connection pool is not initialised.")

    deadline = time.monotonic() + _ACQUIRE_TIMEOUT_S
    conn = None
    while conn is None:
        try:
            conn = _pool.get_connection()
        except mysql.connector.errors.PoolError:
            if time.monotonic() >= deadline:
                log.error("Connection pool exhausted for %.1fs", _ACQUIRE_TIMEOUT_S)
                raise DatabaseError(
                    "The server is busy. Please try again in a moment.") from None
            time.sleep(_ACQUIRE_BACKOFF_S)

    try:
        yield conn
    finally:
        conn.close()          # returns it to the pool, does not really close it


# =============================================================================
#  MySQL error translation
#
#  The stored procedures SIGNAL business failures with MYSQL_ERRNO in the 5000
#  range (see database/04_procedures.sql). Mapping on the NUMBER rather than
#  parsing the message string means a reworded message never breaks the API.
# =============================================================================
_ERRNO_MAP: dict[int, tuple[type, str]] = {
    5001: (NotFoundError,     "Account not found."),
    5002: (BusinessRuleError, "That account is not open for transactions."),
    5003: (ValidationError,   "Amount must be greater than zero."),
    5004: (BusinessRuleError, "Insufficient funds for this operation."),
    5005: (ValidationError,   "Source and destination accounts must differ."),
    5006: (BusinessRuleError, "This exceeds the daily withdrawal limit."),
    5007: (BusinessRuleError, "Account still holds a balance and cannot be closed."),
    5008: (NotFoundError,     "Customer not found."),
    5100: (BusinessRuleError, "Transactions are append-only and cannot be edited."),
    5101: (BusinessRuleError, "Transactions are append-only and cannot be deleted."),
}

# Standard MySQL errors that are really user errors, not server faults.
_SQLSTATE_MAP: dict[int, tuple[type, str]] = {
    1062: (BusinessRuleError, "That value is already in use."),          # duplicate UNIQUE
    1451: (BusinessRuleError, "Other records still depend on this one."),  # FK RESTRICT on delete
    1452: (ValidationError,   "A referenced record does not exist."),      # FK on insert
    3819: (ValidationError,   "A database constraint rejected that value."),  # CHECK
    1213: (DatabaseError,     "The request conflicted with another; please retry."),  # deadlock
}


def _translate(exc: mysql.connector.Error):
    """Turn a driver exception into one of our own, or re-raise."""
    errno = getattr(exc, "errno", None)
    if errno in _ERRNO_MAP:
        cls, default = _ERRNO_MAP[errno]
        # The procedure's own MESSAGE_TEXT is more specific than our default.
        detail = str(getattr(exc, "msg", "")) or default
        return cls(detail.split(": ", 1)[-1] if ": " in detail else detail)
    if errno in _SQLSTATE_MAP:
        cls, message = _SQLSTATE_MAP[errno]
        return cls(message)
    log.exception("Unhandled MySQL error %s", errno)
    return DatabaseError("A database error occurred.")


# =============================================================================
#  Query helpers -- params are ALWAYS passed separately, never interpolated
# =============================================================================
def query(sql: str, params: Sequence[Any] | None = None) -> list[dict]:
    with get_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(sql, params or ())
            return cur.fetchall()
        except mysql.connector.Error as exc:
            raise _translate(exc) from exc
        finally:
            cur.close()


def query_one(sql: str, params: Sequence[Any] | None = None) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: Sequence[Any] | None = None) -> int:
    """Run a write. Returns lastrowid if there was one, else the row count."""
    with get_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(sql, params or ())
            return cur.lastrowid or cur.rowcount
        except mysql.connector.Error as exc:
            raise _translate(exc) from exc
        finally:
            cur.close()


def call_proc(name: str, args: Sequence[Any],
              actor: str | None = None) -> tuple[list, list[list[dict]]]:
    """CALL a stored procedure.

    Returns (out_args, result_sets). The procedure owns its own transaction, so
    there is deliberately no COMMIT here -- see the note at the top of
    database/04_procedures.sql about START TRANSACTION inside a procedure
    implicitly committing an outer one.

    `actor` sets @app_user for the audit triggers. It MUST be set on the same
    connection that runs the procedure -- session variables are per-connection,
    and the pool hands out a different connection on every call, so setting it
    anywhere else would attribute the change to the wrong person or to nobody.
    """
    with get_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            if actor:
                cur.execute("SET @app_user = %s", (actor,))
            raw = cur.callproc(name, args)
            sets = [list(rs.fetchall()) for rs in cur.stored_results()]

            # A dictionary cursor makes callproc() return a DICT keyed
            # '<proc>_arg1', '<proc>_arg2', ... rather than the positional tuple
            # the DB-API describes. Callers want positions, so normalise here
            # instead of making every service know which cursor type was used.
            if isinstance(raw, dict):
                out = [raw[f"{name}_arg{i + 1}"] for i in range(len(args))]
            else:
                out = list(raw)
            return out, sets
        except mysql.connector.Error as exc:
            raise _translate(exc) from exc
        finally:
            cur.close()


@contextmanager
def transaction() -> Iterator[Any]:
    """An explicit unit of work for multi-statement writes that have NO stored
    procedure behind them -- e.g. creating a customer and their first account
    together. Commits on clean exit, rolls back on any exception.

    Never wrap a call_proc() in this: the procedure issues START TRANSACTION,
    which would implicitly commit this one and destroy the atomicity it is
    supposed to provide.
    """
    with get_connection() as conn:
        conn.autocommit = False
        cur = conn.cursor(dictionary=True)
        try:
            yield cur
            conn.commit()
        except mysql.connector.Error as exc:
            conn.rollback()
            raise _translate(exc) from exc
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
            conn.autocommit = True


def execute_as(sql: str, params: Sequence[Any] | None = None,
               actor: str | None = None) -> int:
    """execute(), but with @app_user set on the same connection first, so the
    audit triggers attribute the change to a person. Used by the non-procedure
    write paths (customer edits, KYC changes, account status changes)."""
    with get_connection() as conn:
        cur = conn.cursor()
        try:
            if actor:
                cur.execute("SET @app_user = %s", (actor,))
            cur.execute(sql, params or ())
            return cur.lastrowid or cur.rowcount
        except mysql.connector.Error as exc:
            raise _translate(exc) from exc
        finally:
            cur.close()
