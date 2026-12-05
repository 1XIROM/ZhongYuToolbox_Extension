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
title 云笔记答题混合版
set "MIX_DIR=%~dp0pipeline\mix\"
cd /d "%MIX_DIR%" || (
  echo [错误] 无法进入混合版目录："%MIX_DIR%"
  exit /b 2
)
if /i "%~1"=="--help" goto :help
if /i "%~1"=="/help" goto :help
set "ACTION="
set "ROUTE=mix"
if not "%~1"=="" goto :run
:menu
set "ROUTE=mix"
if not exist "%MIX_DIR%state\account.dpapi" echo 首次使用请选择 5，配置云笔记账号和答题线路。
echo.
echo WorkBuddy 请使用仓库根目录的 答题-WorkBuddy.bat。
echo Codex 与 DeepSeek 按云笔记根目录下的文件夹名称匹配，忽略大小写。
echo   DeepSeek Harness -^> DeepSeek Harness 或兼容 API
echo   Codex            -^> Codex CLI
echo 1. 只读自检并统计云笔记
echo 2. 生成本地答案
echo 3. 生成答案并回传通过校验的结果
echo 4. 仅回传已渲染的本地结果
echo 5. 首次配置或更改账号和答题线路
echo 6. 按已配置的线路每 10 秒扫描、答题并回传
echo.
echo 7. 自定义监测功能
echo 8. 单次生成本地答案，允许带 [FA] 的 DeepSeek 笔记使用完全访问
echo.
echo D. 每 10 秒扫描、答题并回传，仅运行 DeepSeek Harness 和 Codex
echo I. 持续监测并启用 Codex 生图
echo S. 持续监测并启用主屏截屏回传
echo L. 查看近期失败和任务日志
echo R. 按本地任务号恢复
choice /c 12345678ISLRD /n /m "请选择 [1-8/D/I/S/L/R]："
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if errorlevel 13 (
  set "ROUTE=dual"
  set "ACTION=--run --upload --watch 10 --ds-engine harness"
  goto :run
)
if errorlevel 12 (
  set "ACTION=--recover --upload"
  goto :run
)
if errorlevel 11 (
  set "ACTION=--recent-failures"
  goto :run
)
if errorlevel 10 (
  set "ACTION=--run --upload --watch 10 --screenshot"
  goto :run
)
if errorlevel 9 (
  set "ACTION=--run --upload --watch 10 --codex-image-debug"
  goto :run
)
if errorlevel 8 (
  set "ACTION=--run --ds-full-access"
  goto :run
)
if errorlevel 7 (
  goto :watch_options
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
goto :run
:watch_options
set "ACTION=--run --upload --watch 10"
choice /n /m "允许带 [FA] 的 DeepSeek 笔记使用完全访问？[Y/N] "
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if not errorlevel 2 set "ACTION=%ACTION% --ds-full-access"
choice /n /m "启用 Codex 生图？[Y/N] "
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if not errorlevel 2 set "ACTION=%ACTION% --codex-image-debug"
choice /n /m "启用截屏笔记？[Y/N] "
if errorlevel 255 exit /b 2
if not errorlevel 1 exit /b 130
if not errorlevel 2 set "ACTION=%ACTION% --screenshot"
:run
call "%MIX_DIR%bootstrap.bat"
if errorlevel 1 goto :bootstrap_failed
"%PYEXE%" %PYARGS% -B "%MIX_DIR%pipeline.py" --route %ROUTE% %ACTION% %*
set "RC=%ERRORLEVEL%"
echo.
echo 退出码：%RC%
if /i "%ACTION%"=="--setup" goto :menu
if /i "%ACTION%"=="--recover --upload" goto :menu
if "%~1"=="" call :pause_cn
exit /b %RC%
:bootstrap_failed
if "%~1"=="" call :pause_cn
exit /b 2
:help
call "%MIX_DIR%bootstrap.bat" help
if errorlevel 1 exit /b 2
"%PYEXE%" %PYARGS% -B "%MIX_DIR%pipeline.py" --route mix --help
echo.
echo Codex 自定义模型：--codex-profile PROFILE --codex-model MODEL
echo Codex 本地开源模型：--codex-oss --codex-model MODEL
echo DeepSeek 兼容 API：设置 MIX_DS_API_KEY、MIX_DS_API_BASE 和 MIX_DS_MODEL，
echo   然后传入 --ds-engine api。DeepSeek Harness 可用 --ds-profile PROFILE，
echo   或用 --ds-provider PROVIDER --ds-model MODEL 选择已配置的模型。
echo 双线路监测：--route dual --run --upload --watch 10 --ds-engine harness
echo 完全访问：--ds-full-access 仅对标题带 [FA] 的 DeepSeek Harness 笔记生效。
echo WorkBuddy 独立入口：答题-WorkBuddy.bat
echo 添加 --upload 即允许向云端回传结果。
exit /b 0
:pause_cn
echo 按任意键继续…
pause >nul
exit /b 0
