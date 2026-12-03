@echo off
echo ============================================
echo   Kassets PirateShip Label Bot - Setup
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python is not installed.
    echo Download from https://python.org/downloads
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

echo Installing dependencies...
pip install -r requirements.txt

echo.
echo ============================================
echo   Setup complete!
echo.
echo   NEXT STEPS:
echo   1. Edit config.json - set your bot_secret
echo   2. Run: python bot.py
echo   3. Log into PirateShip in the browser
echo   4. Set the bot URL in Kassets Settings
echo ============================================
pause
