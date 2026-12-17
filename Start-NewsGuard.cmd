@echo off
cd /d "%~dp0"
echo NewsGuard - http://127.0.0.1:5050/detect
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" app.py
) else (
  python app.py
)
if errorlevel 1 pause
