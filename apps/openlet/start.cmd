@echo off
setlocal
cd /d "%~dp0"
if not exist openlet.py cd /d "%~dp0..\.."
python -B openlet.py web --port 0 --open
if errorlevel 1 pause
