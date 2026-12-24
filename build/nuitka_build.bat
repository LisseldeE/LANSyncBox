@echo off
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

REM Use the MSVC toolchain (cl) for the Windows build.
REM CI release pins cl 14.5 (the compiler used by the working R1.2.7.0 build).
REM Local builds use the newest installed MSVC (14.3 on the dev machine).
set "MSVC_OPT=--msvc=latest"
if /i "%~1"=="ci" set "MSVC_OPT=--msvc=14.5"
python -u -m nuitka --standalone --assume-yes-for-downloads --windows-console-mode=disable --noinclude-pytest-mode=nofollow --noinclude-setuptools-mode=nofollow --noinclude-unittest-mode=nofollow --enable-plugin=pyside6 --include-qt-plugins=multimedia --include-package=certifi --include-package-data=certifi --include-package=comtypes --include-package=cryptography --include-package=uvicorn --include-package-data=web --nofollow-import-to=PIL --output-dir=".\dist" --windows-icon-from-ico="..\icon.ico" --company-name="Lisselde_E" --product-name="LANSyncBox" --file-description="LANSyncBox" --product-version="%APPVER%" --file-version="%APPVER%" --copyright="Copyright (c) 2026 Lisselde_E" --include-data-file="..\icon.ico"="icon.ico" --remove-output --show-progress --show-memory --jobs=4 %MSVC_OPT% "..\LANSyncBox.py"
if errorlevel 1 (
  echo [ERROR] Nuitka build failed.
  if "%~1"=="" pause
  exit /b 1
)

REM Copy the updater beside the main exe only when auto-update is enabled.
REM Microsoft Store builds set ENABLE_CHECK_UPDATE=False and skip it.
set "ENABLE_UPDATE="
for /f "delims=" %%a in ('python -c "import sys; sys.path.insert(0, '..'); from config import Config; print(Config.ENABLE_CHECK_UPDATE)"') do set "ENABLE_UPDATE=%%a"
if /i not "%ENABLE_UPDATE%"=="True" (
  echo Updater skipped: ENABLE_CHECK_UPDATE is not True.
  if "%~1"=="" pause
  exit /b 0
)
if not exist "..\assets\LANSyncBoxUpdater.exe" (
  echo [ERROR] Missing updater: ..\assets\LANSyncBoxUpdater.exe
  if "%~1"=="" pause
  exit /b 1
)
copy /y "..\assets\LANSyncBoxUpdater.exe" "dist\LANSyncBox.dist\LANSyncBoxUpdater.exe" >nul
if errorlevel 1 (
  echo [ERROR] Failed to copy LANSyncBoxUpdater.exe.
  if "%~1"=="" pause
  exit /b 1
)
echo Updater: dist\LANSyncBox.dist\LANSyncBoxUpdater.exe
if "%~1"=="" pause
