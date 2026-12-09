@echo off
title JEJAK - Workspace Logbook
cd /d "%~dp0app"
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:5000"
echo Menjalankan JEJAK di http://127.0.0.1:5000 ...
echo Tutup jendela ini untuk menghentikan server.
echo.
py app.py
pause
