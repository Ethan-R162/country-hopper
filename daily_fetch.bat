@echo off
rem Daily fare fetch for Country Hopper. Run by daily_task.py (Task Scheduler); safe to run by hand.
rem Exits with 1 if any step failed, so daily_task.py can retry.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set FAILED=0
echo ===== %date% %time% ===== >> fetch.log
rem Weekly backup of data.db before anything changes it (backups/, keeps the last 4)
".venv\Scripts\python.exe" backup_db.py >> fetch.log 2>&1
".venv\Scripts\python.exe" fetch_data.py >> fetch.log 2>&1
if errorlevel 1 set FAILED=1
echo exit code %errorlevel% >> fetch.log
rem Second home: Stockholm (ARN, NYO), see homes.py
".venv\Scripts\python.exe" fetch_data.py --home STO >> fetch.log 2>&1
if errorlevel 1 set FAILED=1
echo stockholm exit code %errorlevel% >> fetch.log
rem Third home: Berlin (BER), added 9 Dec 2026
".venv\Scripts\python.exe" fetch_data.py --home BER >> fetch.log 2>&1
if errorlevel 1 set FAILED=1
echo berlin exit code %errorlevel% >> fetch.log
rem ignav live calendars for watched routes: does nothing while IGNAV_DAILY = False in ignav.py
".venv\Scripts\python.exe" fill_ignav.py --daily >> fetch.log 2>&1
if errorlevel 1 set FAILED=1
echo ignav exit code %errorlevel% >> fetch.log
rem Fares between destination cities (multi-country trips): routes in use daily, the rest weekly
".venv\Scripts\python.exe" fetch_links.py --daily >> fetch.log 2>&1
if errorlevel 1 set FAILED=1
echo links exit code %errorlevel% >> fetch.log
rem Build site.db for the website and upload it (upload needs GITHUB_TOKEN in .env)
".venv\Scripts\python.exe" export_site_db.py >> fetch.log 2>&1
if errorlevel 1 set FAILED=1
echo export exit code %errorlevel% >> fetch.log
rem One-line data health check (coverage, stale data, outliers, failures, upload). Never fails the run.
".venv\Scripts\python.exe" data_health.py --summary >> fetch.log 2>&1
exit /b %FAILED%
