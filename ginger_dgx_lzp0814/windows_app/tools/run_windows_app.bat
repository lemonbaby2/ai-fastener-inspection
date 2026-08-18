@echo off
setlocal

set "ROOT=%~dp0.."
set "QTDIR=E:\Qt\6.8.0\msvc2022_64"
set "DEPLOY_EXE=%ROOT%\build-msvc-qt\deploy\DGX_Platform_Console.exe"
set "BUILD_EXE=%ROOT%\build-msvc-qt\DGX_Platform_Console.exe"

set "PATH=%QTDIR%\bin;%PATH%"
rem Production/teaching builds use the role login gate by default. Set GINGER_OPEN_LAB=1 for local mock-only labs.
set "GINGER_REQUIRE_LOGIN=1"

if exist "%DEPLOY_EXE%" (
  start "" "%DEPLOY_EXE%"
  exit /b 0
)

if exist "%BUILD_EXE%" (
  start "" "%BUILD_EXE%"
  exit /b 0
)

echo App executable not found. Run tools\build_windows_msvc_qt.bat first.
exit /b 1
