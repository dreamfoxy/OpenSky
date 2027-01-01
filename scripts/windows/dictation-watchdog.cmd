@echo off
rem Keep the local dictation services answering: Whisper on 8178 and
rem Qwen3-VL on 8686. A healthy service is never touched; a missing one is
rem started through the start scripts named in dictation.toml (see
rem docs\REFERENCE.md). Runs "opensky dictation" from the repo's venv:
rem   dictation-watchdog.cmd               watch every 5 s (the default)
rem   dictation-watchdog.cmd status        one status line per service
rem   dictation-watchdog.cmd ensure        start anything missing, once
rem   dictation-watchdog.cmd watch --once  a single pass of the watch loop
rem   dictation-watchdog.cmd --interval 2  watch, checking every 2 s
setlocal EnableExtensions DisableDelayedExpansion
set "ROOT=%~dp0..\.."
if exist "%ROOT%\.venv\Scripts\python.exe" (
  set "PY=%ROOT%\.venv\Scripts\python.exe"
) else (
  echo The repo virtual environment was not found at "%ROOT%\.venv".
  exit /b 1
)
set "ARGS=%*"
if not defined ARGS set "ARGS=watch"
"%PY%" -m opensky.cli dictation %ARGS%
exit /b %ERRORLEVEL%
