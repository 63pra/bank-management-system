@echo off
REM  Run every check: schema, tests, API, benchmarks, analytics.
setlocal
if not exist venv ( echo Run setup.bat first. & pause & exit /b 1 )
call venv\Scripts\activate.bat

echo.
echo  === 1/4  Schema verification (38 checks) ===
python scripts\verify_schema.py
echo.
echo  NOTE: verify_schema.py rebuilds the database WITHOUT seed data.
echo        Reloading it now so the app still has data...
python scripts\setup_db.py --with-seed

echo.
echo  === 2/4  Test suite (143 tests) ===
python -m pytest

echo.
echo  === 3/4  End-to-end API check (67 endpoints) ===
python scripts\smoke_test.py

echo.
echo  === 4/4  Analytical queries (12 business questions) ===
python scripts\run_analytics.py

echo.
echo  Done. To benchmark the indexes:  python scripts\benchmark.py
pause
