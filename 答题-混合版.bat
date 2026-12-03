@echo off
setlocal EnableExtensions
chcp 65001 >nul
rem A double-click launches without arguments. Keep explicit CLI invocations scriptable.
if not "%~1"=="" goto :launcher_ready
set "MIX_ELEVATE_BATCH=%~f0"
set "MIX_ELEVATE_DIRECTORY=%~dp0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command ^
  "$user = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent()); if ($user.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 10 };" ^
  "try { $q = [char]34; $arguments = '/d /v:off /s /c ' + $q + $q + $env:MIX_ELEVATE_BATCH + $q + $q;" ^
  "Start-Process -FilePath ($env:SystemRoot + '\System32\cmd.exe') -ArgumentList $arguments -WorkingDirectory $env:MIX_ELEVATE_DIRECTORY -Verb RunAs -ErrorAction Stop; exit 0 }" ^
  "catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }"
if "%errorlevel%"=="10" goto :launcher_ready
if "%errorlevel%"=="0" exit /b 0
echo [ERROR] Windows administrator approval was declined or the launcher could not be started.
pause
exit /b 2
:launcher_ready
set "MIX_ELEVATE_BATCH="
set "MIX_ELEVATE_DIRECTORY="
set "PYTHONIOENCODING=utf-8"
title Cloud note answer - WorkBuddy + DeepSeek + Codex
set "MIX_DIR=%~dp0pipeline\mix\"
set "LEGACY_WB_BAT=%~dp0答题-WorkBuddy-笔记唤醒.bat"
set "ZY_WB_PIPELINE_DIR=%~dp0pipeline"
cd /d "%MIX_DIR%" || exit /b 2
if /i "%~1"=="--workbuddy-dry" goto :workbuddy_dry
if /i "%~1"=="--help" goto :help
if /i "%~1"=="/help" goto :help
set "ACTION="
set "START_LEGACY_WB="
if not "%~1"=="" goto :run
:menu
if not exist "%MIX_DIR%state\account.dpapi" echo First run: select 5 to configure your cloud account and model routes.
echo.
echo WorkBuddy uses the original note-wake launcher.
echo Codex and DeepSeek match exact cloud root-folder names (case-insensitive):
echo   DeepSeek Harness -^> DeepSeek Harness or compatible API
echo   Codex            -^> Codex CLI
echo 1. Read-only check: local tools and cloud note count
echo 2. Prepare local answers
echo 3. Prepare answers and upload checked results
echo 4. Upload already-rendered local results only
echo 5. First-time setup / change account and model routes
echo 6. Watch and prepare/upload every 10 seconds
echo.
echo 7. Watch with WorkBuddy, DeepSeek FA, Codex image generation and screenshots
echo 8. Prepare local answers once with DeepSeek FA enabled
echo 9. Start the original WorkBuddy note-wake launcher
echo.
echo I. Watch Codex and DeepSeek with Codex image debug enabled
echo S. Watch Codex and DeepSeek and upload primary-screen captures from the screenshot folder
choice /c 123456789IS /n /m "Select [1-9/I/S]: "
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if errorlevel 11 (
  set "ACTION=--run --upload --watch 10 --screenshot"
  goto :run
)
if errorlevel 10 (
  set "ACTION=--run --upload --watch 10 --codex-image-debug"
  goto :run
)
if errorlevel 9 goto :workbuddy
if errorlevel 8 (
  set "ACTION=--run --ds-full-access"
  goto :run
)
if errorlevel 7 (
  set "START_LEGACY_WB=1"
  set "ACTION=--run --upload --watch 10 --ds-full-access --codex-image-debug --screenshot"
  goto :run
)
if errorlevel 6 (
  set "ACTION=--run --upload --watch 10"
  goto :run
)
if errorlevel 5 (
  set "ACTION=--setup"
  goto :run
)
if errorlevel 4 (
  set "ACTION=--upload"
  goto :run
)
if errorlevel 3 (
  set "ACTION=--run --upload"
  goto :run
)
if errorlevel 2 (
  set "ACTION=--run"
  goto :run
)
set "ACTION=--check"
:run
call "%MIX_DIR%bootstrap.bat"
if errorlevel 1 goto :bootstrap_failed
if defined START_LEGACY_WB (
  call :legacy_workbuddy
  if errorlevel 1 echo [WARN] Original WorkBuddy launcher did not complete. Continuing with Codex and DeepSeek.
)
"%PYEXE%" %PYARGS% -B "%MIX_DIR%pipeline.py" --route mix %ACTION% %*
set "RC=%ERRORLEVEL%"
echo.
echo Exit code: %RC%
if /i "%ACTION%"=="--setup" goto :menu
if "%~1"=="" pause
exit /b %RC%
:workbuddy
call :legacy_workbuddy
exit /b %ERRORLEVEL%
:workbuddy_dry
call :legacy_workbuddy /dry
exit /b %ERRORLEVEL%
:legacy_workbuddy
if not exist "%LEGACY_WB_BAT%" (
  echo [ERROR] Original WorkBuddy launcher missing: "%LEGACY_WB_BAT%"
  exit /b 2
)
call "%LEGACY_WB_BAT%" %1
exit /b %ERRORLEVEL%
:bootstrap_failed
if "%~1"=="" pause
exit /b 2
:help
call "%MIX_DIR%bootstrap.bat" help
if errorlevel 1 exit /b 2
"%PYEXE%" %PYARGS% -B "%MIX_DIR%pipeline.py" --route mix --help
echo.
echo Codex custom model: --codex-profile PROFILE --codex-model MODEL
echo Codex OSS model: --codex-oss --codex-model MODEL
echo DeepSeek compatible API: set MIX_DS_API_KEY, MIX_DS_API_BASE, MIX_DS_MODEL,
echo   then pass --ds-engine api. DeepSeek Harness uses --ds-profile PROFILE,
echo   or --ds-provider PROVIDER --ds-model MODEL for a configured custom model.
echo FA: --ds-full-access enables full access only for DeepSeek Harness titles containing fa.
echo Run with --workbuddy-dry to preview the original WorkBuddy launcher.
echo Add --upload only when you intend to write results to the cloud.
exit /b 0
