@echo off
rem Start the dictation watchdog at sign-in (per-user, no admin).
rem   dictation-autostart.cmd install    add the startup shortcut
rem   dictation-autostart.cmd uninstall  remove it again
rem Only the shortcut in the current user's Startup folder is touched; the
rem WorkBuddy services' own startup entries are left alone.
setlocal EnableExtensions DisableDelayedExpansion
set "HERE=%~dp0"
set "TARGET=%HERE%dictation-watchdog.cmd"
set "LINK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\OpenSky-DictationWatchdog.lnk"
if /i "%~1"=="install" goto install
if /i "%~1"=="uninstall" goto uninstall
echo usage: dictation-autostart.cmd install ^| uninstall
exit /b 2

:install
if not exist "%TARGET%" (
  echo Missing "%TARGET%".
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK); $s.TargetPath = '%TARGET%'; $s.WorkingDirectory = '%HERE%'; $s.WindowStyle = 7; $s.Description = 'OpenSky dictation watchdog'; $s.Save()"
if errorlevel 1 exit /b 1
echo Installed: %LINK%
exit /b 0

:uninstall
if exist "%LINK%" del /q "%LINK%"
echo Removed: %LINK%
exit /b 0
