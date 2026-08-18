@echo off
setlocal EnableExtensions

set "PACKAGE_NAME=Ginger_DGX_RainClassroom_Portable_20260801.zip"
set "INSTALL_DIR=%LOCALAPPDATA%\GingerDGXTeachingConsole"
set "APP_EXE=%INSTALL_DIR%\Ginger_DGX_Teaching_Console.exe"

echo Installing Ginger DGX Teaching Console...

if exist "%~dp0vc_redist.x64.exe" (
  echo Checking Microsoft Visual C++ runtime...
  start /wait "" "%~dp0vc_redist.x64.exe" /install /quiet /norestart
)

if not exist "%~dp0%PACKAGE_NAME%" (
  echo ERROR: %PACKAGE_NAME% not found.
  pause
  exit /b 2
)

if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%~dp0%PACKAGE_NAME%' -DestinationPath '%INSTALL_DIR%' -Force"
set "INSTALL_EXIT=%ERRORLEVEL%"

if not "%INSTALL_EXIT%"=="0" (
  echo ERROR: Package extraction failed with exit code %INSTALL_EXIT%.
  pause
  exit /b %INSTALL_EXIT%
)

echo Install finished.

if exist "%APP_EXE%" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + '\Ginger DGX 智能机器人雨课堂.lnk'); $s.TargetPath=$env:LOCALAPPDATA + '\GingerDGXTeachingConsole\Ginger_DGX_Teaching_Console.exe'; $s.WorkingDirectory=$env:LOCALAPPDATA + '\GingerDGXTeachingConsole'; $s.Description='Ginger + DGX 智能机器人雨课堂与实训平台'; $s.Save()"
  start "" "%APP_EXE%"
)

exit /b 0
