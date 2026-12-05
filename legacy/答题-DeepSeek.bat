@echo off
rem ===========================================================================
rem  Cloud note  ->  input  ->  DeepSeek  ->  draft  ->  HTML  ->  cloud PDF
rem
rem  Unattended and long running: double-click it and leave it open.
rem
rem  What it does:
rem    0) bring up the toolbox stack if it is not running yet: serve.js on
rem       8088, Chrome with remote debugging on 9222, and ONE
rem       "node html2note.js --watch --check-cloud --interval 1000" process.
rem       That single process owns both the cloud scan (every 10 s, the value
rem       of cloud.intervalMs in config.json) and the output scan (every 1 s),
rem       so two processes never drive the same browser page.
rem    1) note_answer.py --watch checks input\ every second. A note counts as
rem       complete when its resources.json is there and can be parsed (that is
rem       the last file html2note writes), so a half-downloaded folder is never
rem       answered and also never waits for a fixed number of seconds.
rem    2) notes are picked from sub-directories whose name contains "DS"
rem       (any case) first; when there is none it falls back to input\ and
rem       says why in the log.
rem    3) a note already recorded in .workbuddy\cloud-seen.json,
rem       wake_note_seen.json, uploaded.json or answer-ledger.json is skipped
rem       (only the ledger is written here).
rem    4) notes of one series (ds 140 and ds 140.1 are series 140) share one
rem       DSH session, one at a time; notes without a number stay independent.
rem    5) the model only writes the Markdown draft; the script runs
rem         pipeline.py render <draft> --check   (up to 3 rewrites)
rem         pipeline.py publish <staged> --md <draft>
rem       and writes output\<number> <topic>.html. When 3 rewrites still fail,
rem       a built-in "cannot answer" page is published instead, so every note
rem       leaves one HTML and nothing is silent.
rem    6) the html2note watcher turns every new HTML into a PDF and uploads it
rem       to the cloud note; the script's own ledger records note -> HTML.
rem
rem  This file is a companion of the toolbox launcher and never modifies it:
rem  the original launcher, its folders and its config stay untouched.
rem
rem  ASCII only on purpose: cmd reads a .bat with the OEM codepage (936 on
rem  Chinese Windows), so Chinese bytes here would be garbled before
rem  "chcp 65001" takes effect. All Chinese output comes from note_answer.py.
rem
rem  Options (forwarded to the python script):
rem    /once             run one round, then exit
rem    /watch-interval N check input\ every N seconds (default 1)
rem    /cloud-interval N scan the cloud every N seconds only when this bat did
rem                      not start the html2note watcher (default 10)
rem    /all              answer every note that has no answer yet (default)
rem    /limit N          answer at most N notes per round
rem    /only TEXT        only notes whose title/id part contains TEXT
rem    /engine harness   use local dsh headless CLI (default)
rem    /engine api       use an OpenAI-compatible HTTP endpoint
rem    /force            re-answer notes that already have an answer
rem    /no-cloud         skip the cloud scan, only use what is in input\
rem    /cloud-all        full backfill on the cloud side (first run only)
rem    /no-dedup         ignore the three .workbuddy ledgers this run
rem    /ds-root PATH     scan PATH for "DS" note folders instead of this root
rem    /no-upload        do not convert/upload HTML this run
rem    /keep-rea         keep the 229 reverse-engineering tools in the request
rem    /dry              print the plan, call no model, write nothing
rem    /no-start         do not start the 8088/9222/watcher stack
rem    /help             show the full option list
rem ===========================================================================
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title Cloud note - answer pipeline
set "ROOT=%~dp0..\pipeline"
if defined ZY_WB_PIPELINE_DIR set "ROOT=%ZY_WB_PIPELINE_DIR%"
cd /d "%ROOT%" || exit /b 2
set "PYTHONIOENCODING=utf-8"
set "ORCH=%ROOT%\scripts\note_answer.py"
set "STACK=0"
set "TOOLBOX="

echo ===========================================================================
echo   Cloud note  --^>  DeepSeek  --^>  output\^<number^> ^<topic^>.html
echo ===========================================================================
echo   root      : %ROOT%
echo   script    : %ORCH%
echo   key from  : DEEPSEEK_API_KEY  /  .workbuddy\deepseek.key  /  config.api.key
echo   args      : %*
echo ===========================================================================
echo.

if not exist "%ORCH%" goto :no_orch

rem --- locate python: PATH first, then the portable copy the toolbox ships ---
set "PY="
where python >nul 2>&1
if not errorlevel 1 (
  python -c "import sys" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  if exist "%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe" (
    set "PY=%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe"
  )
)
if not defined PY goto :no_python

rem --- help only: start nothing, just let the script print its options ---
if /i "%~1"=="/help" goto :run
if /i "%~1"=="/?" goto :run

rem --- step 0: the stack that downloads notes and uploads HTML -------------
if /i "%~1"=="/no-start" (
  echo   stack     : /no-start - not starting 8088/9222/html2note watcher
  goto :run
)

if not exist "%ROOT%\html2note.js" (
  echo   [warn] html2note.js not found in %ROOT% - the cloud scan and the
  echo          PDF upload will not run; the pipeline still answers input\.
  goto :run
)

set "TOOLBOX=%~dp0..\web-toolbox"
if defined ZY_TOOLBOX_DIR set "TOOLBOX=%ZY_TOOLBOX_DIR%"
if not exist "%TOOLBOX%\serve.js" (
  echo   [warn] serve.js not found - the toolbox page is not
  echo          started; cloud download needs it. Continuing with input\.
  goto :run
)

where node >nul 2>&1
if errorlevel 1 (
  echo   [warn] node.exe not found in PATH - cannot start the toolbox stack
  echo          or the html2note watcher. Continuing with input\.
  goto :run
)

echo   toolbox   : %TOOLBOX%

netstat -ano | findstr ":8088" | findstr "LISTENING" >nul 2>&1
if errorlevel 1 (
  echo   start     : serve.js 8088
  start "Toolbox serve" /min /D "%TOOLBOX%" cmd /k node serve.js 8088
) else (
  echo   port 8088 : already listening
)

set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" (
  echo   [warn] Chrome not found - the toolbox page cannot be opened.
  echo          Cloud download will fail until Chrome is installed.
  set "CHROME="
)

netstat -ano | findstr ":9222" | findstr "LISTENING" >nul 2>&1
if errorlevel 1 (
  if defined CHROME (
    echo   start     : Chrome 9222 http://127.0.0.1:8088/
    start "" "%CHROME%" --remote-debugging-port=9222 --user-data-dir="%TEMP%\zhongyu-toolbox-chrome-prof" --no-proxy-server --no-first-run --no-default-browser-check --window-size=1440,960 http://127.0.0.1:8088/
  )
) else (
  echo   port 9222 : already listening
)

if not exist "%ROOT%\.workbuddy\" mkdir "%ROOT%\.workbuddy"

rem one long-running html2note: cloud scan (10 s from config) + output scan (1 s)
powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'node.exe' -and $_.CommandLine -like '*html2note*' }; if ($p) { Write-Host '  watcher   : already running' } else { Start-Process node -ArgumentList 'html2note.js','--watch','--check-cloud','--interval','1000' -WorkingDirectory '%ROOT%' -WindowStyle Hidden -RedirectStandardOutput '%ROOT%\.workbuddy\html2note-watch.log' -RedirectStandardError '%ROOT%\.workbuddy\html2note-watch.err.log'; Write-Host '  watcher   : started (cloud 10 s, output 1 s)' }"

rem wait up to ~15 s for the two ports, so the first cloud round is not wasted
set /a WAITN=0
:waitstack
netstat -ano | findstr ":8088" | findstr "LISTENING" >nul 2>&1
if errorlevel 1 goto :waitmore
netstat -ano | findstr ":9222" | findstr "LISTENING" >nul 2>&1
if errorlevel 1 goto :waitmore
set "STACK=1"
goto :run
:waitmore
set /a WAITN+=1
if %WAITN% geq 15 goto :stackwarn
ping -n 2 127.0.0.1 >nul
goto :waitstack

:stackwarn
echo   [warn] 8088/9222 did not come up in 15 s. The pipeline keeps running;
echo          the watcher will retry the cloud scan every 10 s.

:run
echo python   : %PY%
if "%STACK%"=="1" (
  set "DEFARGS=/watch /no-cloud /no-upload"
  echo mode     : watch, cloud scan + output scan owned by html2note watcher
) else (
  set "DEFARGS=/watch"
  echo mode     : watch, cloud scan and upload done by the pipeline itself
)
echo run      : note_answer.py !DEFARGS! %*
echo log      : %ROOT%\.workbuddy\note_answer.log
echo            %ROOT%\.workbuddy\html2note-watch.log   (watcher, if started)
echo.

"%PY%" "%ORCH%" !DEFARGS! %*
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo [DONE] pipeline finished, exit code 0.
) else (
  echo [FAIL] exit code %RC% - read the messages above, nothing failed silently.
)
echo        answers  : %ROOT%\output\   one HTML per note, printed above
echo        drafts   : %ROOT%\.workbuddy\auto\drafts\   the Markdown the model wrote
echo        ledger   : %ROOT%\.workbuddy\answer-ledger.json   note -^> HTML
echo        full log : %ROOT%\.workbuddy\note_answer.log
echo        harness  : every note is one DSH session, the series share one; its
echo                   title carries the note name, and opening it shows the
echo                   request and the model reply of that note, turn by turn.
echo.

rem unattended: never wait for a key, always return the real exit code
exit /b %RC%

:no_orch
echo [ERROR] missing script: "%ORCH%"
echo         Put note_answer.py back under %ROOT%\scripts\ or restore this bat
echo         next to the note repository.
echo.
exit /b 2

:no_python
echo [ERROR] Python 3 was not found.
echo         Either install Python 3.10+ and add it to PATH, or put the portable
echo         interpreter at:
echo           %%USERPROFILE%%\.workbuddy\binaries\python\versions\3.13.12\python.exe
echo.
exit /b 2
