@echo off
cd /d "%~dp0"
title Kassets PirateShip Bot - Installer
echo ============================================
echo   Kassets PirateShip Label Bot - Setup
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if %errorlevel% equ 0 goto PYTHON_OK

echo Python not found. Downloading Python installer...
powershell -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe' -OutFile '%TEMP%\python-installer.exe'"
if not exist "%TEMP%\python-installer.exe" goto PYTHON_FAIL

echo Installing Python...
"%TEMP%\python-installer.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_doc=0
del "%TEMP%\python-installer.exe" >nul 2>&1

set "PATH=%LOCALAPPDATA%\Programs\Python\Python312\;%LOCALAPPDATA%\Programs\Python\Python312\Scripts\;%PATH%"
python --version >nul 2>&1
if %errorlevel% equ 0 goto PYTHON_OK

echo.
echo Python installed but not in PATH yet.
echo Please CLOSE this window and run install.bat again.
pause
exit /b 1

:PYTHON_FAIL
echo ERROR: Could not download Python.
echo Please download manually from https://python.org/downloads
echo Make sure to check "Add Python to PATH" during install.
pause
exit /b 1

:PYTHON_OK
echo Python found:
python --version
echo.

:: Check Chrome
echo Checking for Chrome...
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" echo Chrome found.
if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" echo Chrome found.

echo.
echo Installing Python dependencies...
pip install -r requirements.txt
if %errorlevel% neq 0 python -m pip install -r requirements.txt

echo.
echo ============================================
echo   Setup complete!
echo.
echo   NEXT STEPS:
echo   1. Edit config.json - set your bot_secret
echo   2. Double-click start.bat to run the bot
echo   3. Log into PirateShip in the browser
echo   4. Set the bot URL in Kassets Settings
echo ============================================
pause
