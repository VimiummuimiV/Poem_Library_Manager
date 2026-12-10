@echo off
setlocal

set "WATCHER_FOLDER=%~dp0"
for %%I in ("%WATCHER_FOLDER%..") do set "PROJECT_FOLDER=%%~fI"
set "PATCH_FOLDER=%PROJECT_FOLDER%\_patches"
set "LOG_PATH=%PATCH_FOLDER%\watcher.log"
set "SCRIPT_PATH=%WATCHER_FOLDER%Watch-ZipPatches.ps1"
set "LAUNCHER_ERROR_LOG=%TEMP%\ZipPatchWatcher_%RANDOM%_%RANDOM%.err"

if not exist "%SCRIPT_PATH%" (
    echo ERROR: Watch-ZipPatches.ps1 was not found in:
    echo "%WATCHER_FOLDER%"
    echo.
    pause
    exit /b 1
)

if not exist "%PATCH_FOLDER%" mkdir "%PATCH_FOLDER%"
if not exist "%PATCH_FOLDER%" (
    echo ERROR: Could not create patch folder:
    echo "%PATCH_FOLDER%"
    echo.
    pause
    exit /b 1
)

if not exist "%LOG_PATH%" (
    > "%LOG_PATH%" echo [%date% %time%] Watcher launcher started.
) else (
    >> "%LOG_PATH%" echo.
    >> "%LOG_PATH%" echo [%date% %time%] Watcher launcher started.
)

echo.
echo Starting ZIP Patch Watcher...
echo Watcher: "%WATCHER_FOLDER%"
echo Project: "%PROJECT_FOLDER%"
echo Patch folder: "%PATCH_FOLDER%"
echo Log: "%LOG_PATH%"
echo.

rem Keep PowerShell stderr separate: the watcher writes to watcher.log itself.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_PATH%" 2>> "%LAUNCHER_ERROR_LOG%"
set "EXIT_CODE=%ERRORLEVEL%"

rem Merge startup/parser errors only after PowerShell has released its files.
if exist "%LAUNCHER_ERROR_LOG%" (
    for %%F in ("%LAUNCHER_ERROR_LOG%") do if %%~zF GTR 0 (
        >> "%LOG_PATH%" echo.
        >> "%LOG_PATH%" echo [launcher] PowerShell error output:
        type "%LAUNCHER_ERROR_LOG%" >> "%LOG_PATH%"
        echo.
        echo --- PowerShell error output ---
        type "%LAUNCHER_ERROR_LOG%"
        echo -------------------------------
    )
    del "%LAUNCHER_ERROR_LOG%" >nul 2>&1
)

>> "%LOG_PATH%" echo [%date% %time%] PowerShell exit code: %EXIT_CODE%

echo.
if not "%EXIT_CODE%"=="0" (
    echo Watcher stopped with error code %EXIT_CODE%.
    echo.
    echo --- Watcher log ---
    type "%LOG_PATH%"
) else (
    echo Watcher stopped.
)
echo.
echo Log file: "%LOG_PATH%"
echo.
echo Press any key to close this window...
pause >nul
endlocal
