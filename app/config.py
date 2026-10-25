"""Configuration, read entirely from the environment.

No credential appears in this file or anywhere else in the repository. `.env`
is git-ignored; `.env.example` documents the keys with placeholder values.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _require(key: str) -> str:
    """Fail loudly at startup rather than mysteriously at the first query."""
    value = os.getenv(key)
    if not value:
        raise RuntimeError(
            f"{key} is not set. Copy .env.example to .env and fill it in."
        )
    return value


class Config:
    SECRET_KEY = _require("SECRET_KEY")

    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", 3306))
    DB_USER = _require("DB_USER")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "bank_db")
    DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", 5))

    BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", 12))
    PERMANENT_SESSION_LIFETIME = timedelta(
        minutes=int(os.getenv("SESSION_LIFETIME_MINUTES", 30))
    )

    # Session cookie hardening. SECURE is off in development because there is
    # no TLS on localhost; ProductionConfig turns it on.
    SESSION_COOKIE_HTTPONLY = True      # JavaScript cannot read the cookie -> XSS cannot steal it
    SESSION_COOKIE_SAMESITE = "Lax"     # blocks the cross-site form-post CSRF path
    SESSION_COOKIE_SECURE = False

    JSON_SORT_KEYS = False


class TestConfig(Config):
    DB_NAME = os.getenv("DB_TEST_NAME", "bank_db_test")
    TESTING = True
    # bcrypt at cost 12 takes ~250ms; a suite that creates dozens of employees
    # would spend most of its runtime hashing. 4 is safe for tests only.
    BCRYPT_ROUNDS = 4


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
