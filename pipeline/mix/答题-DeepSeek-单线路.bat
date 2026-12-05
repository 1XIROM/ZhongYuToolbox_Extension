@echo off
setlocal EnableExtensions
set "MIX_ENTRYPOINT=%~f0"
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
title Cloud note answer - DeepSeek Harness
cd /d "%~dp0"
if /i "%~1"=="--help" goto :help
if /i "%~1"=="/help" goto :help
set "ACTION="
if not "%~1"=="" goto :run
:menu
if not exist "%~dp0state\account.dpapi" echo First run: select 5 to configure your cloud account and model routes.
echo.
echo DeepSeek route: exact cloud root folder "DeepSeek Harness" ^(case-insensitive^).
echo 1. Read-only check: local tools and cloud note count
echo 2. Prepare local answers
echo 3. Prepare answers and upload checked results
echo 4. Upload already-rendered local results only
echo 5. First-time setup / change account and model routes
echo 6. Watch and prepare/upload every 10 seconds
echo.
echo 7. Watch and upload every 10 seconds with DeepSeek FA enabled
echo 8. Prepare local answers once with DeepSeek FA enabled
echo.
choice /c 12345678 /n /m "Select [1-8]: "
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if errorlevel 8 (
  set "ACTION=--run --ds-full-access"
  goto :run
)
if errorlevel 7 (
  set "ACTION=--run --upload --watch 10 --ds-full-access"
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
"%PYEXE%" %PYARGS% -B "%~dp0pipeline.py" --route deepseek %ACTION% %*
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
"%PYEXE%" %PYARGS% -B "%~dp0pipeline.py" --route deepseek --help
echo.
echo DeepSeek compatible API: set MIX_DS_API_KEY, MIX_DS_API_BASE, MIX_DS_MODEL,
echo   then pass --ds-engine api. DeepSeek Harness uses --ds-profile PROFILE,
echo   or --ds-provider PROVIDER --ds-model MODEL for a configured custom model.
echo FA: --ds-full-access enables full access only for DeepSeek Harness titles containing fa.
echo Add --upload only when you intend to write results to the cloud.
exit /b 0
