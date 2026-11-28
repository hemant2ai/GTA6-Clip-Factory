@echo off
title GTA 6 Clip Factory Studio
cd /d "%~dp0"
echo Syncing Master Sheet JSON and README...
python master_sheet.py sync
echo.
echo Opening Command Center at http://127.0.0.1:8000 ...
start "" http://127.0.0.1:8000
python -m http.server 8000
pause
