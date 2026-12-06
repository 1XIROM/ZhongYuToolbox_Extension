@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "MIX_ENTRYPOINT=%~f0"
set "MIX_LAUNCH_ROUTE=deepseek"
set "MIX_LAUNCH_ELEVATE="
"%~dp0bootstrap.bat" %*
