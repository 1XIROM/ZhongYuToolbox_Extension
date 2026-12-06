@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "MIX_ENTRYPOINT=%~f0"
set "MIX_LAUNCH_ROUTE=mix"
set "MIX_LAUNCH_ELEVATE=1"
"%~dp0pipeline\mix\bootstrap.bat" %*
