@echo off
setlocal EnableExtensions
set "MIX_ENTRYPOINT=%~f0"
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
echo [错误] 未获得 Windows 管理员权限，或启动失败。
call :pause_cn
exit /b 2
:launcher_ready
set "MIX_ELEVATE_BATCH="
set "MIX_ELEVATE_DIRECTORY="
set "PYTHONIOENCODING=utf-8"
title 云笔记答题 - WorkBuddy
set "MIX_DIR=%~dp0pipeline\mix\"
cd /d "%MIX_DIR%" || (
  echo [错误] 无法进入答题程序目录："%MIX_DIR%"
  exit /b 2
)
if /i "%~1"=="--help" goto :help
if /i "%~1"=="/help" goto :help
set "ACTION="
if not "%~1"=="" goto :run
:menu
if not exist "%MIX_DIR%state\account.dpapi" echo 首次使用请选择 5，配置云笔记账号。
echo.
echo 读取云笔记根目录的 WorkBuddy 文件夹，结果回传到同一文件夹。
echo 1. 只读自检并统计笔记
echo 2. 单次投递并生成本地答案
echo 3. 单次投递并回传已通过校验的结果
echo 4. 仅回传已渲染的本地结果
echo 5. 配置学校账号
echo 6. 每 10 秒扫描、投递并回传
echo 9. 绑定 WorkBuddy 专用会话
echo L. 查看近期失败和任务日志
echo R. 恢复 WorkBuddy 任务
choice /c 1234569LR /n /m "请选择 [1-6/9/L/R]："
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if errorlevel 9 (
  set "ACTION=--recover --upload"
  goto :run
)
if errorlevel 8 (
  set "ACTION=--recent-failures"
  goto :run
)
if errorlevel 7 (
  set "ACTION=--workbuddy-bind"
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
"%PYEXE%" %PYARGS% -B "%MIX_DIR%pipeline.py" %ACTION% %* --route workbuddy
set "RC=%ERRORLEVEL%"
echo.
echo 退出码：%RC%
if "%~1"=="" goto :menu
exit /b %RC%
:bootstrap_failed
if "%~1"=="" call :pause_cn
exit /b 2
:help
call "%MIX_DIR%bootstrap.bat" help
if errorlevel 1 exit /b 2
echo WorkBuddy 专用入口：--check、--setup、--workbuddy-bind、--run、--upload、--recover。
echo 持续监测：--run --upload --watch 10
"%PYEXE%" %PYARGS% -B "%MIX_DIR%pipeline.py" --route workbuddy --help
exit /b %ERRORLEVEL%
:pause_cn
echo 按任意键继续…
pause >nul
exit /b 0
