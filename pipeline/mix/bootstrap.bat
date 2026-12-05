@echo off
rem Export the Python command into the caller's setlocal scope.
set "MIX_BOOT_LOG="
if /i not "%~1"=="help" (
  if not exist "%~dp0logs\runs\" mkdir "%~dp0logs\runs" 2>nul
  set "MIX_BOOT_LOG=%~dp0logs\runs\launcher.log"
)
if defined MIX_BOOT_LOG >>"%MIX_BOOT_LOG%" echo [%date% %time%] startup "%MIX_ENTRYPOINT%"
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
  if defined MIX_BOOT_LOG >>"%MIX_BOOT_LOG%" echo [%date% %time%] missing-python exit 2
  echo [错误] 找不到 Python 3.10 或更新版本，请安装后重新打开。
  exit /b 2
)
:found
if /i "%~1"=="help" exit /b 0
"%PYEXE%" %PYARGS% -IB "%~dp0bootstrap.py"
if errorlevel 1 (
  if defined MIX_BOOT_LOG >>"%MIX_BOOT_LOG%" echo [%date% %time%] bootstrap exit 2
  exit /b 2
)
if defined MIX_BOOT_LOG >>"%MIX_BOOT_LOG%" echo [%date% %time%] bootstrap exit 0
set "PYEXE=%~dp0.venv\Scripts\python.exe"
set "PYARGS="
exit /b 0
