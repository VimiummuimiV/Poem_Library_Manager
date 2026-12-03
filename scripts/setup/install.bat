@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "VENV=%ROOT%\.venv"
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

if not exist "%VENV%\Scripts\pythonw.exe" (
    call :say "Creating the virtual environment..."
    %PYTHON% -m venv "%VENV%" >> "%LOG%" 2>&1 || call :fail "The virtual environment could not be created."
)

call :say "Installing Python packages from requirements.txt..."
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip >> "%LOG%" 2>&1
"%VENV%\Scripts\python.exe" -m pip install -r "%ROOT%\requirements.txt" >> "%LOG%" 2>&1 || call :fail "Packages could not be installed, see the log."
"%VENV%\Scripts\python.exe" -c "import PyQt6.QtWidgets, docx" >> "%LOG%" 2>&1 || call :fail "PyQt6 or python-docx could not be imported, see the log."

call :say "Creating shortcuts on the desktop and in the Start menu..."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0shortcuts.ps1" -Root "%ROOT%" >> "%LOG%" 2>&1 || call :fail "The shortcuts could not be created, see the log."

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
