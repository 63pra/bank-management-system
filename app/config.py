from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _require(key: str) -> str:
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

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False

    JSON_SORT_KEYS = False


class TestConfig(Config):
    DB_NAME = os.getenv("DB_TEST_NAME", "bank_db_test")
    TESTING = True
    BCRYPT_ROUNDS = 4


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
