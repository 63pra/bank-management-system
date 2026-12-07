#!/usr/bin/env python3

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "database"

FILES = [
    "01_schema.sql",
    "02_indexes.sql",
    "03_views.sql",
    "04_procedures.sql",
    "05_triggers.sql",
]


def load_config(test: bool) -> dict:
    load_dotenv(ROOT / ".env")
    cfg = {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": os.getenv("DB_PORT", "3306"),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_TEST_NAME", "bank_db_test") if test
        else os.getenv("DB_NAME", "bank_db"),
    }
    return cfg


def run_sql_file(path: Path, cfg: dict, target_db: str) -> None:
    sql = path.read_text(encoding="utf-8")

    if target_db != "bank_db":
        sql = sql.replace("bank_db", target_db)

    cmd = [
        "mysql",
        f"--host={cfg['host']}",
        f"--port={cfg['port']}",
        f"--user={cfg['user']}",
        "--default-character-set=utf8mb4",
        "--show-warnings",
    ]
    env = os.environ.copy()
    if cfg["password"]:
        env["MYSQL_PWD"] = cfg["password"]

    proc = subprocess.run(
        cmd, input=sql, text=True, encoding="utf-8", errors="replace", env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        print(f"  FAILED: {path.name}", file=sys.stderr)
        print(proc.stderr.strip(), file=sys.stderr)
        sys.exit(proc.returncode)

    out = proc.stdout.strip()
    if out:
        for line in out.splitlines():
            print(f"    {line}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the bank_db schema.")
    ap.add_argument("--with-seed", action="store_true",
                    help="also load database/06_seed.sql")
    ap.add_argument("--no-indexes", action="store_true",
                    help="skip 02_indexes.sql")
    ap.add_argument("--test", action="store_true",
                    help="build the test database instead of the main one")
    args = ap.parse_args()

    cfg = load_config(args.test)
    target = cfg["database"]

    files = list(FILES)
    if args.no_indexes:
        files.remove("02_indexes.sql")
    if args.with_seed:
        files.append("06_seed.sql")

    print(f"Target database : {target}")
    print(f"MySQL host      : {cfg['host']}:{cfg['port']} as {cfg['user']}")
    print()

    for name in files:
        path = SQL_DIR / name
        if not path.exists():
            if name == "06_seed.sql":
                print(f"  {name} not found -- run scripts/generate_seed.py first.")
                sys.exit(1)
            print(f"  {name} not found, skipping.")
            continue
        print(f"  applying {name} ...")
        run_sql_file(path, cfg, target)

    print()
    print("Done.")


if __name__ == "__main__":
    main()
