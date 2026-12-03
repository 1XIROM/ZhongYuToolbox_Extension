@echo off
rem Export the Python command into the caller's setlocal scope.
set "PYEXE="
set "PYARGS="
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" -IBc "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
  if not errorlevel 1 set "PYEXE=%~dp0.venv\Scripts\python.exe"
)
if defined PYEXE goto :found
py -3 -IBc "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
if not errorlevel 1 (
  set "PYEXE=py"
  set "PYARGS=-3"
  goto :found
)
python -IBc "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
if not errorlevel 1 set "PYEXE=python"
if not defined PYEXE (
  echo [ERROR] Python 3.10 or newer was not found. Install it and reopen this launcher.
  exit /b 2
)
:found
if /i "%~1"=="help" exit /b 0
"%PYEXE%" %PYARGS% -IB "%~dp0bootstrap.py"
if errorlevel 1 exit /b 2
set "PYEXE=%~dp0.venv\Scripts\python.exe"
set "PYARGS="
exit /b 0
