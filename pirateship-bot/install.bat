@echo off
cd /d "%~dp0"
title Kassets PirateShip Bot - Installer
echo ============================================
echo   Kassets PirateShip Label Bot - Setup
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Python not found. Installing Python...
    echo.
    echo Downloading Python installer...
    powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe' -OutFile '%TEMP%\python-installer.exe'}"
    if %errorlevel% neq 0 (
        echo ERROR: Could not download Python.
        echo Please download manually from https://python.org/downloads
        echo Make sure to check "Add Python to PATH" during install.
        pause
        exit /b 1
    )
    echo Installing Python (this may take a minute)...
    "%TEMP%\python-installer.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_doc=0
    if %errorlevel% neq 0 (
        echo Automatic install failed. Launching manual installer...
        echo IMPORTANT: Check "Add Python to PATH" at the bottom!
        "%TEMP%\python-installer.exe"
    )
    del "%TEMP%\python-installer.exe" >nul 2>&1
    echo.
    echo Python installed. Refreshing PATH...
    :: Refresh PATH
    set "PATH=%LOCALAPPDATA%\Programs\Python\Python312\;%LOCALAPPDATA%\Programs\Python\Python312\Scripts\;%PATH%"
    python --version >nul 2>&1
    if %errorlevel% neq 0 (
        echo.
        echo Python installed but not in PATH yet.
        echo Please CLOSE this window and run install.bat again.
        pause
        exit /b 1
    )
)

echo Python found:
python --version
echo.

:: Check pip
pip --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Installing pip...
    python -m ensurepip --upgrade
)

:: Check Chrome
echo Checking for Chrome...
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" (
    echo Chrome found.
) else if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" (
    echo Chrome found.
) else if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" (
    echo Chrome found.
) else (
    echo.
    echo WARNING: Google Chrome not detected.
    echo The bot requires Chrome. Download from https://google.com/chrome
    echo.
)

echo.
echo Installing Python dependencies...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    python -m pip install -r requirements.txt
)

echo.
echo ============================================
echo   Setup complete!
echo.
echo   NEXT STEPS:
echo   1. Edit config.json - set your bot_secret
echo   2. Double-click start.bat to run the bot
echo   3. Log into PirateShip in the browser
echo   4. Set the bot URL in Kassets Settings
echo      (use http://YOUR-IP:5555)
echo ============================================
pause
