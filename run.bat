@echo off
REM  Start the Bank Management System. Run setup.bat first.
setlocal

if not exist venv (
  echo  No virtual environment found. Run setup.bat first.
  pause
  exit /b 1
)
call venv\Scripts\activate.bat

echo.
echo  ================================================
echo   Bank Management System
echo  ================================================
echo   Open:  http://127.0.0.1:5000
echo.
echo   Sign in with:
echo     admin@bmsbank.example.com  /  Password@123
echo.
echo   Press Ctrl+C in this window to stop the server.
echo  ================================================
echo.

start "" http://127.0.0.1:5000
python run.py
pause
