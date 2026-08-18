@echo off
setlocal
set "APPDIR=%~dp0"
set "SERVER_URL=http://192.168.1.217:8877/"
if exist "%APPDIR%server_url.txt" set /p SERVER_URL=<"%APPDIR%server_url.txt"

set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%LocalAppData%\Microsoft\Edge\Application\msedge.exe"

if exist "%EDGE%" (
  start "" "%EDGE%" --app="%SERVER_URL%" --start-maximized
) else (
  start "" "%SERVER_URL%"
)
endlocal

