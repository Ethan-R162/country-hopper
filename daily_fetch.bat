@echo off
rem Daily fare fetch for Country Hopper. Run by Windows Task Scheduler; safe to run by hand.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ===== %date% %time% ===== >> fetch.log
".venv\Scripts\python.exe" fetch_data.py >> fetch.log 2>&1
echo exit code %errorlevel% >> fetch.log
rem ignav live calendars for watched routes: does nothing while IGNAV_DAILY = False in ignav.py
".venv\Scripts\python.exe" fill_ignav.py --daily >> fetch.log 2>&1
echo ignav exit code %errorlevel% >> fetch.log
rem Fares between destination cities (multi-country trips): routes in use daily, the rest weekly
".venv\Scripts\python.exe" fetch_links.py --daily >> fetch.log 2>&1
echo links exit code %errorlevel% >> fetch.log
rem Build site.db for the website and upload it (upload needs GITHUB_TOKEN in .env)
".venv\Scripts\python.exe" export_site_db.py >> fetch.log 2>&1
echo export exit code %errorlevel% >> fetch.log
