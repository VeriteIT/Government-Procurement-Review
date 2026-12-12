@echo off
rem Nightly update for Windows Task Scheduler: open notices, new awards,
rem build with AI reading, publish to GitHub Pages. See README.md.
rem Set "Start in" to the repository folder, or leave it: the next line moves there.
cd /d "%~dp0.."
rem Write the log as UTF-8 (titles can be in Sinhala or Tamil).
set PYTHONUTF8=1
if not exist logs mkdir logs
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set TODAY=%%d
".venv\Scripts\python.exe" -u -m redflags daily >> "logs\daily-%TODAY%.log" 2>&1
exit /b %ERRORLEVEL%
