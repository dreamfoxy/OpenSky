@echo off
rem OpenSky in the notification area: one icon to start OpenSky and its
rem Control Center. Right-click the icon to start, stop or quit.
powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0opensky-tray.ps1"
