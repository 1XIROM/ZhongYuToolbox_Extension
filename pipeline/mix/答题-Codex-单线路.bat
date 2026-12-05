@echo off
setlocal EnableExtensions
set "MIX_ENTRYPOINT=%~f0"
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
title Cloud note answer - Codex
cd /d "%~dp0"
if /i "%~1"=="--help" goto :help
if /i "%~1"=="/help" goto :help
set "ACTION="
if not "%~1"=="" goto :run
:menu
if not exist "%~dp0state\account.dpapi" echo First run: select 5 to configure your cloud account and model routes.
echo.
echo Codex cloud-note route: exact root folder "Codex" (case-insensitive).
echo 1. Read-only check: local tools and cloud note count
echo 2. Prepare local answers
echo 3. Prepare answers and upload checked results
echo 4. Upload already-rendered local results only
echo 5. First-time setup / change account and model routes
echo.
echo 6. Watch every 10 seconds and upload checked results
echo.
echo 7. Watch Codex notes with on-demand image generation
choice /c 1234567 /n /m "Select [1-7]: "
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if errorlevel 7 (
  set "ACTION=--run --upload --watch 10 --codex-image-debug"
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
call "%~dp0bootstrap.bat"
if errorlevel 1 goto :bootstrap_failed
"%PYEXE%" %PYARGS% -B "%~dp0pipeline.py" --route codex %ACTION% %*
set "RC=%ERRORLEVEL%"
echo.
echo Exit code: %RC%
if /i "%ACTION%"=="--setup" goto :menu
if "%~1"=="" pause
exit /b %RC%
:bootstrap_failed
if "%~1"=="" pause
exit /b 2
:help
call "%~dp0bootstrap.bat" help
if errorlevel 1 exit /b 2
"%PYEXE%" %PYARGS% -B "%~dp0pipeline.py" --route codex --help
echo.
echo Default Codex model: use the local Codex CLI configuration.
echo Non-official Codex model: add --codex-profile PROFILE --codex-model MODEL.
echo Codex OSS model: add --codex-oss --codex-model MODEL.
exit /b 0
