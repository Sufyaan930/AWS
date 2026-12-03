@echo off
title Stations Manager

rem Run from the folder this file is in, so no path needs editing
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo The virtual environment was not found.
    echo Run these commands once in this folder, then start this file again:
    echo.
    echo     python -m venv venv
    echo     venv\Scripts\activate
    echo     pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

echo Starting Stations Manager... close this window to stop it.
"venv\Scripts\python.exe" stations.py

echo.
echo The app has stopped. Check the messages above for the reason.
pause