#!/usr/bin/env bash
# One-time setup (macOS / Linux). Windows users: run setup.bat instead.
set -e
cd "$(dirname "$0")"

echo; echo "  Bank Management System - Setup"; echo

command -v python3 >/dev/null || { echo "  [X] python3 not found"; exit 1; }
command -v mysql   >/dev/null || { echo "  [X] mysql client not found"; exit 1; }
echo "  [OK] $(python3 --version)"
echo "  [OK] $(mysql --version)"

[ -d venv ] || { echo "  [..] Creating virtual environment..."; python3 -m venv venv; }
# shellcheck disable=SC1091
source venv/bin/activate
echo "  [OK] Virtual environment active"

echo "  [..] Installing dependencies..."
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
echo "  [OK] Dependencies installed"

if [ ! -f .env ]; then
  cp .env.example .env
  echo
  echo "  ------------------------------------------------"
  echo "   ACTION NEEDED: edit .env and set"
  echo "     DB_USER=root"
  echo "     DB_PASSWORD=your-mysql-root-password"
  echo "  ------------------------------------------------"
  read -r -p "  Press Enter once you have saved .env... "
fi

echo "  [..] Generating seed data..."
python scripts/generate_seed.py
echo "  [..] Building the database..."
python scripts/setup_db.py --with-seed

echo; echo "  Setup complete.  Now run:  ./run.sh"; echo
