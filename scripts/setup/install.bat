@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "LOG=%ROOT%\install_log.txt"

echo Installation started at %date% %time% > "%LOG%"
call :say "Project folder: %ROOT%"

if not exist "%ROOT%\requirements.txt" call :fail "requirements.txt not found in %ROOT%"
if not exist "%ROOT%\src\main.py" call :fail "src\main.py not found in %ROOT%"

set "PYTHON="
for %%C in ("py -3" "python") do (
    if not defined PYTHON (
        %%~C -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PYTHON=%%~C"
    )
)
if not defined PYTHON call :fail "Python 3.10 or newer was not found. Install it from python.org and run this file again."
call :say "Using: %PYTHON%"

rem the check the app itself runs at every start: it installs what is missing with this Python
call :say "Installing Python packages from requirements.txt..."
pushd "%ROOT%\src"
%PYTHON% -c "from helpers.dependencies import ensure_dependencies; ensure_dependencies()" >> "%LOG%" 2>&1 || call :fail "Packages could not be installed, see the log."
popd

set "PYTHONW="
for /f "usebackq delims=" %%P in (`%PYTHON% -c "import pathlib, sys; print(pathlib.Path(sys.executable).with_name('pythonw.exe'))"`) do set "PYTHONW=%%P"
if not exist "%PYTHONW%" call :fail "pythonw.exe was not found next to the Python that was used."

call :say "Creating shortcuts on the desktop and in the Start menu..."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0shortcuts.ps1" -Root "%ROOT%" -Pythonw "%PYTHONW%" >> "%LOG%" 2>&1 || call :fail "The shortcuts could not be created, see the log."

call :say "Installation finished at %date% %time%."
echo.
echo Start Poem Library with its shortcut. Log file: %LOG%
pause
exit /b 0

:say
echo %~1
echo %~1 >> "%LOG%"
exit /b 0

:fail
echo ERROR: %~1
echo ERROR: %~1 >> "%LOG%"
pause
exit 1
