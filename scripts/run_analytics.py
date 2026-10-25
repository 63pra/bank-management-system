#!/usr/bin/env python3
"""Run database/analytical_queries.sql and print the results.

    python scripts/run_analytics.py                 # pretty tables to stdout
    python scripts/run_analytics.py --markdown      # markdown, for the docs

The --markdown mode is what generates the result tables in
docs/analytics_report.md, so the numbers in the write-up are produced by the
same file a reviewer can run. They cannot drift from the queries.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL = ROOT / "database" / "analytical_queries.sql"

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

MYSQL = ["mysql",
         f"--host={os.getenv('DB_HOST', '127.0.0.1')}",
         f"--port={os.getenv('DB_PORT', '3306')}",
         f"--user={os.getenv('DB_USER', 'root')}",
         "--default-character-set=utf8mb4", "-B",
         os.getenv("DB_NAME", "bank_db")]
ENV = os.environ.copy()
if os.getenv("DB_PASSWORD"):
    ENV["MYSQL_PWD"] = os.getenv("DB_PASSWORD")


def split_blocks(text: str) -> list[tuple[str, str, str]]:
    """Split the file into (id, title, sql) on the `-- Qn.` banner comments."""
    blocks = []
    chunks = re.split(r"^-- =+\n(?=-- Q\d+\.)", text, flags=re.M)
    for chunk in chunks[1:]:
        header, _, rest = chunk.partition("-- ===")
        first = header.splitlines()[0]
        m = re.match(r"-- (Q\d+)\.\s*(.*)", first.strip())
        if not m:
            continue
        qid, title = m.group(1), m.group(2).strip()
        # A question may wrap onto a second comment line; stop at the blank
        # comment line that separates the question from the "Features:" notes.
        for ln in header.splitlines()[1:]:
            body = ln[2:].strip() if ln.startswith("--") else ""
            if not body:
                break
            title += " " + body
        sql = rest.split("=\n", 1)[-1] if "=\n" in rest else rest
        sql = "\n".join(ln for ln in sql.splitlines()
                        if not ln.strip().startswith("--")).strip()
        if sql:
            blocks.append((qid, title, sql))
    return blocks


def run(sql: str) -> tuple[list[str], list[list[str]]]:
    p = subprocess.run(MYSQL, input=sql, text=True, env=ENV,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip())
    lines = [ln for ln in p.stdout.strip().splitlines() if ln]
    if not lines:
        return [], []
    header = lines[0].split("\t")
    rows = [ln.split("\t") for ln in lines[1:]]
    return header, rows


def as_markdown(header: list[str], rows: list[list[str]], limit: int = 12) -> str:
    if not header:
        return "_(no rows)_"
    out = ["| " + " | ".join(header) + " |",
           "|" + "|".join("---" for _ in header) + "|"]
    for r in rows[:limit]:
        out.append("| " + " | ".join(c if c != "NULL" else "—" for c in r) + " |")
    if len(rows) > limit:
        out.append(f"| _… {len(rows) - limit} more rows_ |"
                   + " |" * (len(header) - 1))
    return "\n".join(out)


def as_table(header: list[str], rows: list[list[str]], limit: int = 12) -> str:
    if not header:
        return "  (no rows)"
    widths = [max(len(h), *(len(r[i]) for r in rows[:limit])) if rows else len(h)
              for i, h in enumerate(header)]
    line = "  " + "  ".join(h.ljust(widths[i]) for i, h in enumerate(header))
    sep = "  " + "  ".join("-" * w for w in widths)
    body = ["  " + "  ".join(c.ljust(widths[i]) for i, c in enumerate(r))
            for r in rows[:limit]]
    more = [f"  ... {len(rows) - limit} more rows"] if len(rows) > limit else []
    return "\n".join([line, sep] + body + more)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--only", help="run one query, e.g. Q3")
    args = ap.parse_args()

    blocks = split_blocks(SQL.read_text(encoding="utf-8"))
    if args.only:
        blocks = [b for b in blocks if b[0].lower() == args.only.lower()]

    for qid, title, sql in blocks:
        try:
            header, rows = run(sql)
        except RuntimeError as exc:
            print(f"\n### {qid} FAILED\n{exc}\n")
            continue
        if args.markdown:
            print(f"\n<!-- {qid} -->\n")
            print(as_markdown(header, rows))
        else:
            print(f"\n{'=' * 78}\n{qid}. {title}\n{'=' * 78}")
            print(as_table(header, rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
