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
        autocommit=True,
        time_zone="+00:00",
    )
    log.info("MySQL pool ready: %s@%s/%s",
             config.DB_USER, config.DB_HOST, config.DB_NAME)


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
        conn.close()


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

_SQLSTATE_MAP: dict[int, tuple[type, str]] = {
    1062: (BusinessRuleError, "That value is already in use."),
    1451: (BusinessRuleError, "Other records still depend on this one."),
    1452: (ValidationError,   "A referenced record does not exist."),
    3819: (ValidationError,   "A database constraint rejected that value."),
    1213: (DatabaseError,     "The request conflicted with another; please retry."),
}


def _translate(exc: mysql.connector.Error):
    errno = getattr(exc, "errno", None)
    if errno in _ERRNO_MAP:
        cls, default = _ERRNO_MAP[errno]
        detail = str(getattr(exc, "msg", "")) or default
        return cls(detail.split(": ", 1)[-1] if ": " in detail else detail)
    if errno in _SQLSTATE_MAP:
        cls, message = _SQLSTATE_MAP[errno]
        return cls(message)
    log.exception("Unhandled MySQL error %s", errno)
    return DatabaseError("A database error occurred.")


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
    with get_connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            if actor:
                cur.execute("SET @app_user = %s", (actor,))
            raw = cur.callproc(name, args)
            sets = [list(rs.fetchall()) for rs in cur.stored_results()]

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
