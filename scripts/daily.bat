@echo off
rem Nightly update for Windows Task Scheduler. See README.md.
rem 1. take the latest code from GitHub (if that fails, carry on with the code already here)
rem 2. open notices, new awards, build with AI reading, publish the dashboard
rem 3. push the run report (logs, records, AI readings) to the run-reports branch
cd /d "%~dp0.."
rem Write the log as UTF-8 (titles can be in Sinhala or Tamil).
set PYTHONUTF8=1
if not exist logs mkdir logs
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set TODAY=%%d
set LOG=logs\daily-%TODAY%.log
echo ==== Updating the code >> "%LOG%"
git pull --ff-only >> "%LOG%" 2>&1
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt >> "%LOG%" 2>&1
".venv\Scripts\python.exe" -u -m redflags daily >> "%LOG%" 2>&1
exit /b %ERRORLEVEL%
