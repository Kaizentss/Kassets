@echo off
cd /d "C:\KassetsBot"
start "" pythonw.exe gui.py 2>nul
if %errorlevel% neq 0 start "" python.exe gui.py 2>nul
