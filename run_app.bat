@echo off
REM Double-click to start Smart Traffic Monitor from the source code.
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel%==0 (set PY=python) else (set PY=py)

%PY% -c "import customtkinter, ultralytics, lap" >nul 2>nul
if not %errorlevel%==0 (
    echo First run: installing required packages, please wait...
    %PY% -m pip install -r requirements.txt
)

%PY% app.py %*
if not %errorlevel%==0 pause
