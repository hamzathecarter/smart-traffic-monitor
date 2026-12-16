@echo off
REM ==========================================================================
REM  Builds SmartTrafficMonitor.exe (Windows) with PyInstaller.
REM  Double-click this file. The result is in:  dist\SmartTrafficMonitor\
REM  Zip that whole folder to share it or attach it to a GitHub Release.
REM ==========================================================================
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel%==0 (set PY=python) else (set PY=py)

echo [1/4] Installing packages...
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt pyinstaller
if not %errorlevel%==0 goto :error

echo [2/4] Downloading the YOLOv8n model (if missing)...
if not exist yolov8n.pt %PY% -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
if not exist yolov8n.pt goto :error

echo [3/4] Building the app (this takes a few minutes)...
%PY% -m PyInstaller --noconfirm --clean --windowed ^
    --name SmartTrafficMonitor ^
    --icon assets\icon.ico ^
    --add-data "assets;assets" ^
    --add-data "yolov8n.pt;." ^
    --collect-all ultralytics ^
    --collect-all customtkinter ^
    --collect-all lap ^
    app.py
if not %errorlevel%==0 goto :error

echo [4/4] Done!
echo Your app is in: dist\SmartTrafficMonitor\SmartTrafficMonitor.exe
explorer dist\SmartTrafficMonitor
pause
exit /b 0

:error
echo.
echo Build failed - read the messages above.
pause
exit /b 1
