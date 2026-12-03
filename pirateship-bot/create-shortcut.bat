@echo off
cd /d "%~dp0"
title Creating Desktop Shortcut

echo Creating desktop shortcut for Kassets Bot...

set SCRIPT_PATH=%~dp0Kassets Bot.pyw
set SHORTCUT_PATH=%USERPROFILE%\Desktop\Kassets Bot.lnk

powershell -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT_PATH%'); $s.TargetPath = 'pythonw.exe'; $s.Arguments = '\"%SCRIPT_PATH%\"'; $s.WorkingDirectory = '%~dp0'; $s.Description = 'Kassets PirateShip Label Bot'; $s.Save()"

if exist "%SHORTCUT_PATH%" (
    echo.
    echo Desktop shortcut created!
    echo Look for "Kassets Bot" on your desktop.
) else (
    echo.
    echo Could not create shortcut automatically.
    echo To create manually: right-click desktop, New Shortcut
    echo Target: pythonw.exe "%SCRIPT_PATH%"
)

echo.
pause
