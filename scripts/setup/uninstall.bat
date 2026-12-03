@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "LOG_DIR=%LOCALAPPDATA%\Poem_Library_Manager"
set "LEGACY_DATA_DIR=%USERPROFILE%\PoemLibrary_Data"
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('MyDocuments')"`) do (
    set "DATA_DIR=%%D\Poem_Library_Manager_Data"
    set "OLD_DATA_DIR=%%D\PoemLibrary_Data"
)

if not exist "%ROOT%\src\main.py" (
    echo ERROR: %ROOT% does not look like the Poem Library folder. Nothing was removed.
    pause
    exit /b 1
)

echo This removes Poem Library: shortcuts, log and the project folder:
echo   %ROOT%
choice /c YN /n /m "Continue? [Y/N] "
if errorlevel 2 exit /b 0

echo.
echo Stopping Poem Library...
set "PLM_ROOT=%ROOT%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($env:PLM_ROOT) -and $_.Name -match '^pythonw?\.exe$' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

echo Removing shortcuts and log...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0shortcuts.ps1" -Root "%ROOT%" -Remove
if exist "%LOG_DIR%" rd /s /q "%LOG_DIR%"

rem Your poems are in the library folder you chose and are never touched; this folder holds settings, exports and backups
for %%P in ("%DATA_DIR%" "%OLD_DATA_DIR%" "%LEGACY_DATA_DIR%") do (
    if exist "%%~P" (
        choice /c NY /n /m "Also delete settings, exports and backups in %%~P? [Y/N] "
        if not errorlevel 2 (
            echo Kept %%~P
        ) else (
            rd /s /q "%%~P"
            echo Deleted %%~P
        )
    )
)

choice /c NY /n /m "Delete the project folder %ROOT% (including the virtual environment and this file)? [Y/N] "
if not errorlevel 2 (
    echo Project folder kept.
    pause
    exit /b 0
)

echo Done. The project folder is being removed.
cd /d "%TEMP%"
rem A separate cmd waits until this script exits, then deletes the folder
start "" /min cmd /c ping 127.0.0.1 -n 3 ^>nul ^& rd /s /q "%ROOT%"
exit
