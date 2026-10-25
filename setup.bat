@echo off
REM ===================================================================
REM  Bank Management System - one-time setup (Windows)
REM
REM  Run this ONCE after cloning. It creates the virtual environment,
REM  installs dependencies, generates the seed data, and builds the
REM  database. Then use run.bat to start the application.
REM ===================================================================
setlocal

echo.
echo  ================================================
echo   Bank Management System - Setup
echo  ================================================
echo.

REM ---- 1. check Python -------------------------------------------------
python --version >nul 2>&1
if errorlevel 1 (
  echo  [X] Python is not on your PATH.
  echo      Install Python 3.10+ from python.org and tick
  echo      "Add python.exe to PATH" during installation.
  goto :fail
)
for /f "tokens=*" %%v in ('python --version') do echo  [OK] %%v

REM ---- 2. check MySQL --------------------------------------------------
mysql --version >nul 2>&1
if errorlevel 1 (
  echo  [X] The 'mysql' command is not on your PATH.
  echo      Add this folder to PATH, then open a NEW terminal:
  echo        C:\Program Files\MySQL\MySQL Server 8.0\bin
  goto :fail
)
for /f "tokens=*" %%v in ('mysql --version') do echo  [OK] %%v

REM ---- 3. virtual environment -----------------------------------------
if not exist venv (
  echo  [..] Creating virtual environment...
  python -m venv venv
  if errorlevel 1 goto :fail
)
call venv\Scripts\activate.bat
echo  [OK] Virtual environment active

REM ---- 4. dependencies -------------------------------------------------
echo  [..] Installing dependencies (this takes a minute)...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 goto :fail
echo  [OK] Dependencies installed

REM ---- 5. configuration ------------------------------------------------
if not exist .env (
  copy .env.example .env >nul
  echo.
  echo  ------------------------------------------------
  echo   ACTION NEEDED
  echo  ------------------------------------------------
  echo   A .env file has been created. Notepad will now
  echo   open it. Set these two values and SAVE:
  echo.
  echo     DB_USER=root
  echo     DB_PASSWORD=your-mysql-root-password
  echo.
  echo   Then close Notepad and this script continues.
  echo  ------------------------------------------------
  echo.
  pause
  notepad .env
) else (
  echo  [OK] .env already exists - leaving it alone
)

REM ---- 6. seed data ----------------------------------------------------
echo  [..] Generating seed data (about 20 seconds)...
python scripts\generate_seed.py
if errorlevel 1 goto :fail

REM ---- 7. build the database -------------------------------------------
echo  [..] Building the database...
python scripts\setup_db.py --with-seed
if errorlevel 1 (
  echo.
  echo  [X] Database setup failed. The usual causes:
  echo      - wrong DB_PASSWORD in .env
  echo      - MySQL service not running
  echo        ^(Win+R, type services.msc, start MySQL80^)
  goto :fail
)

echo.
echo  ================================================
echo   Setup complete.  Now run:   run.bat
echo  ================================================
echo.
pause
exit /b 0

:fail
echo.
echo  Setup did not complete. See the message above.
echo.
pause
exit /b 1
