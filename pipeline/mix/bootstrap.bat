@echo off
rem Called by the ASCII entrypoints via a direct batch transfer (no extra CMD process).
set "MIX_PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if "%MIX_LAUNCH_ROUTE%"=="" exit /b 2
if not "%MIX_LAUNCH_ELEVATE%"=="1" goto :ready
if not "%~1"=="" goto :ready
"%MIX_PS%" -NoLogo -NoProfile -NonInteractive -Command ^
  "$user = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent()); if ($user.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 10 };" ^
  "try { $q = [char]34; $file = $env:MIX_ENTRYPOINT; $arguments = '/d /v:off /s /c ' + $q + $q + $file + $q + $q;" ^
  "Start-Process -FilePath ($env:SystemRoot + '\System32\cmd.exe') -ArgumentList $arguments -WorkingDirectory ([IO.Path]::GetDirectoryName($file)) -Verb RunAs -ErrorAction Stop; exit 0 }" ^
  "catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }"
if "%errorlevel%"=="10" goto :ready
if "%errorlevel%"=="0" exit /b 0
chcp 65001 >nul
"%MIX_PS%" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0launcher-errors.ps1" elevation
pause >nul
exit /b 2
:ready
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "MIX_BOOT_LOG="
if /i "%~1"=="--help" goto :choose_python
if /i "%~1"=="/help" goto :choose_python
if /i "%~1"=="-h" goto :choose_python
if not exist "%~dp0logs\runs\" mkdir "%~dp0logs\runs" 2>nul
set "MIX_BOOT_LOG=%~dp0logs\runs\launcher.log"
>>"%MIX_BOOT_LOG%" echo [%date% %time%] startup "%MIX_ENTRYPOINT%"
:choose_python
set "PYEXE="
set "PYARGS="
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" -IB "%~dp0windows_integrity.py" >nul 2>&1
  if not errorlevel 1 (
    "%~dp0.venv\Scripts\python.exe" -IBc "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
    if not errorlevel 1 set "PYEXE=%~dp0.venv\Scripts\python.exe"
  )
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
if defined PYEXE goto :found
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" -IBc "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
  if not errorlevel 1 set "PYEXE=%~dp0.venv\Scripts\python.exe"
)
if defined PYEXE goto :found
if defined MIX_BOOT_LOG >>"%MIX_BOOT_LOG%" echo [%date% %time%] missing-python exit 2
"%MIX_PS%" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0launcher-errors.ps1" python
if "%~1"=="" pause >nul
exit /b 2
:found
"%PYEXE%" %PYARGS% -B "%~dp0launcher.py" %*
exit /b %ERRORLEVEL%
