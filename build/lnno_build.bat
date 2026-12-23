@echo off
title Build LANSyncBox Setup
setlocal

cd /d "%~dp0"

REM Read APP_VERSION from config.py so the version is defined in one place
set "APPVER="
for /f "tokens=2 delims==" %%a in ('findstr /r /c:"APP_VERSION *=" ..\config.py') do set "APPVER=%%a"
set APPVER=%APPVER: =%
set APPVER=%APPVER:"=%
set APPVER=%APPVER:R=%
if "%APPVER%"=="" set "APPVER=1.2.2.0"
echo Version: %APPVER%

REM Locate Inno Setup compiler (ISCC.exe) - cover per-user and system installs.
set "ISCC="
for %%P in (
  "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
  "%LOCALAPPDATA%\Programs\Inno Setup 5\ISCC.exe"
  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
  "C:\Program Files\Inno Setup 6\ISCC.exe"
  "C:\Program Files (x86)\Inno Setup 5\ISCC.exe"
  "C:\Program Files\Inno Setup 5\ISCC.exe"
) do (
  if exist %%P set "ISCC=%%~fP"
)

if "%ISCC%"=="" (
  echo [ERROR] Inno Setup ISCC.exe not found.
  echo         If you installed it elsewhere, compile manually:
  echo         "path\to\ISCC.exe" lansyncbox_setup.iss
  if "%~1"=="" pause
  exit /b 1
)

echo Compiler: %ISCC%
echo Compiling lansyncbox_setup.iss ...
"%ISCC%" /Qp /DMyAppVersion=%APPVER% lansyncbox_setup.iss

if errorlevel 1 (
  echo [ERROR] Compilation failed.
  if "%~1"=="" pause
  exit /b 1
)

echo.
echo Done. Setup saved to: %~dp0dist
if "%~1"=="" pause