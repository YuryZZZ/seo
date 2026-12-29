@echo off
title Search Silo
cd /d "%~dp0"
set "PY="
call :try "..\venv\Scripts\python.exe"
call :try py -3
call :try python
if not defined PY (
  echo Search Silo needs Python 3.10 or newer. Install it from python.org, then open this again.
  rem no pause: this runs unattended
  exit /b 1
)
%PY% -m search_silo.app run
exit /b %errorlevel%
:try
if defined PY exit /b 0
%* -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=%*"
exit /b 0
