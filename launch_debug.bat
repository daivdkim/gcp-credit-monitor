@echo off
cd /d "%~dp0"
python "%~dp0widget.py"
if errorlevel 1 pause
