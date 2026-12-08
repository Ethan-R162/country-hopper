@echo off
rem Daily fare fetch for Country Hopper. Run by Windows Task Scheduler; safe to run by hand.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ===== %date% %time% ===== >> fetch.log
".venv\Scripts\python.exe" fetch_data.py >> fetch.log 2>&1
echo exit code %errorlevel% >> fetch.log
