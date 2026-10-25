#!/usr/bin/env bash
# Start the application. Run ./setup.sh first.
set -e
cd "$(dirname "$0")"
[ -d venv ] || { echo "No virtual environment. Run ./setup.sh first."; exit 1; }
# shellcheck disable=SC1091
source venv/bin/activate
echo
echo "  Bank Management System"
echo "  Open:  http://127.0.0.1:5000"
echo "  Login: admin@bmsbank.example.com / Password@123"
echo "  Ctrl+C to stop."
echo
python run.py
