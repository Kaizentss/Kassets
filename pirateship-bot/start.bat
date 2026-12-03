@echo off
cd /d "%~dp0"
title Kassets PirateShip Bot
echo Starting Kassets PirateShip Bot...
echo.
python bot.py
if %errorlevel% neq 0 (
    echo.
    echo Bot exited with an error.
)
pause
