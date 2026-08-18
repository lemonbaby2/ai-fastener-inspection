@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul

set "ROOT=%~dp0.."
if not defined VSROOT set "VSROOT=D:\OPENCV"
if not defined QTDIR set "QTDIR=D:\Qt\6.8.0\msvc2022_64"
set "BUILDDIR=%ROOT%\build-msvc-qt-v9-release"
set "CMAKE_EXE=%VSROOT%\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
set "CTEST_EXE=%VSROOT%\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\ctest.exe"
set "NINJA_EXE=%VSROOT%\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"

if not exist "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" (
  echo Missing MSVC vcvars64.bat: %VSROOT%\VC\Auxiliary\Build\vcvars64.bat
  exit /b 1
)

if not exist "%QTDIR%\lib\cmake\Qt6\Qt6Config.cmake" (
  echo Missing Qt CMake package: %QTDIR%\lib\cmake\Qt6\Qt6Config.cmake
  exit /b 1
)

if not exist "%CMAKE_EXE%" (
  echo Missing Visual Studio CMake: %CMAKE_EXE%
  exit /b 1
)

if not exist "%NINJA_EXE%" (
  echo Missing Visual Studio Ninja: %NINJA_EXE%
  exit /b 1
)

call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat"
set "PATH=%QTDIR%\bin;!PATH!"
"%CMAKE_EXE%" -S "%ROOT%" -B "%BUILDDIR%" -G Ninja -DCMAKE_MAKE_PROGRAM="%NINJA_EXE%" -DCMAKE_PREFIX_PATH="%QTDIR%" -DCMAKE_BUILD_TYPE=Release
if errorlevel 1 exit /b 1

"%CMAKE_EXE%" --build "%BUILDDIR%" --config Release -- -j1
if errorlevel 1 exit /b 1

"%CTEST_EXE%" --test-dir "%BUILDDIR%" --output-on-failure
if errorlevel 1 exit /b 1

echo Build complete:
echo %BUILDDIR%\DGX_Platform_Console.exe
endlocal
