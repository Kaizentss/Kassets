@echo off
cd /d "%~dp0"
title Kassets PirateShip Bot - Installer
echo ============================================
echo   Kassets PirateShip Label Bot - Installer
echo ============================================
echo.

set INSTALL_DIR=C:\KassetsBot

:: Check for existing installation
if exist "%INSTALL_DIR%\bot.py" (
    echo Existing installation found at %INSTALL_DIR%
    echo.
    echo [1] Update - keep settings, update bot files
    echo [2] Clean Install - remove everything and start fresh
    echo [3] Cancel
    echo.
    set /p CHOICE="Select option (1/2/3): "
    if "%CHOICE%"=="3" goto END
    if "%CHOICE%"=="2" goto CLEAN_INSTALL
    goto UPDATE
)

goto FRESH_INSTALL

:CLEAN_INSTALL
echo.
echo Removing old installation...
:: Save nothing - full wipe
rmdir /s /q "%INSTALL_DIR%" >nul 2>&1
echo Old installation removed.
goto FRESH_INSTALL

:UPDATE
echo.
echo Updating bot files (keeping your settings)...
:: Backup config
if exist "%INSTALL_DIR%\config.json" copy /y "%INSTALL_DIR%\config.json" "%TEMP%\kassets-config-backup.json" >nul
:: Copy new files (overwrite)
xcopy /y /e /i "%~dp0*" "%INSTALL_DIR%" >nul 2>&1
:: Restore config
if exist "%TEMP%\kassets-config-backup.json" (
    copy /y "%TEMP%\kassets-config-backup.json" "%INSTALL_DIR%\config.json" >nul
    del "%TEMP%\kassets-config-backup.json" >nul 2>&1
    echo Settings preserved.
)
echo Files updated.
goto INSTALL_DEPS

:FRESH_INSTALL
echo.
echo Installing to %INSTALL_DIR%...
mkdir "%INSTALL_DIR%" >nul 2>&1
xcopy /y /e /i "%~dp0*" "%INSTALL_DIR%" >nul 2>&1
echo Files copied.

:INSTALL_DEPS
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
set CHROME_FOUND=0
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set CHROME_FOUND=1
if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" set CHROME_FOUND=1
if "%CHROME_FOUND%"=="1" (
    echo Chrome found.
) else (
    echo.
    echo WARNING: Google Chrome not detected.
    echo The bot requires Chrome. Download from https://google.com/chrome
    echo.
)

echo.
echo Installing Python dependencies...
pip install -r "%INSTALL_DIR%\requirements.txt"
if %errorlevel% neq 0 python -m pip install -r "%INSTALL_DIR%\requirements.txt"

:: Create desktop shortcut pointing to C:\KassetsBot
echo.
echo Creating desktop shortcut...
set SHORTCUT_PATH=%USERPROFILE%\Desktop\Kassets Bot.lnk
set SCRIPT_PATH=%INSTALL_DIR%\Kassets Bot.pyw
set ICON_PATH=%INSTALL_DIR%\kassets.ico

:: Find pythonw.exe
set PYTHONW_PATH=
for /f "delims=" %%i in ('where pythonw.exe 2^>nul') do set PYTHONW_PATH=%%i
if "%PYTHONW_PATH%"=="" set PYTHONW_PATH=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe
if not exist "%PYTHONW_PATH%" (
    for /f "delims=" %%i in ('where python.exe 2^>nul') do set PYTHONW_PATH=%%i
)

powershell -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT_PATH%'); $s.TargetPath = '%PYTHONW_PATH%'; $s.Arguments = '\"%SCRIPT_PATH%\"'; $s.WorkingDirectory = '%INSTALL_DIR%'; $s.Description = 'Kassets PirateShip Label Bot'; $s.IconLocation = '%ICON_PATH%'; $s.Save()" >nul 2>&1

if exist "%SHORTCUT_PATH%" (
    echo Desktop shortcut created with Kassets icon.
) else (
    echo Could not create shortcut. You can run from: %INSTALL_DIR%\Kassets Bot.pyw
)

echo.
echo ============================================
echo   Setup complete!
echo.
echo   Installed to: %INSTALL_DIR%
echo.
echo   Launch "Kassets Bot" from your desktop.
echo   First time: go to Settings, set your
echo   Bot Secret and PirateShip login, then
echo   click Start Bot.
echo ============================================

:END
pause
