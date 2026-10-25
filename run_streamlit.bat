@echo off
REM Bank Management System -- Streamlit front end
REM Double-click this, or run it from a terminal in the project folder.

cd /d "%~dp0"

if not exist ".env" (
  echo .env is missing. Copy .env.example to .env and fill in DB_PASSWORD and SECRET_KEY.
  echo     copy .env.example .env
  pause
  exit /b 1
)

python -m streamlit run streamlit_app.py
pause
