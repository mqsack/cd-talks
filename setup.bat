@echo off
rem Creates the GitHub repos and turns on the web pages. Safe to run again.
cd /d "%~dp0"
where git >nul 2>nul || (echo Git is not installed. & goto end)
py rip.py setup
:end
pause
