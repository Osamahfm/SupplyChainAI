@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if not exist "server.py" goto extract
call :find_runtime
if defined runtime goto launch
echo This project requires Python 3.10 or newer with SQLite.
where winget.exe >nul 2>&1 || goto manual_install
choice /C YN /M "Install Python 3.14 now using Windows Package Manager"
if errorlevel 2 exit /b 1
if not errorlevel 1 exit /b 1
winget install --id Python.Python.3.14 --exact --source winget
if errorlevel 1 goto manual_install
call :find_runtime
if defined runtime goto launch
echo Close this window, then double-click Launch.cmd again to use the updated PATH.
pause
exit /b 1

:find_runtime
set "runtime="
set "selector="
if exist ".venv\Scripts\python.exe" call :probe ".venv\Scripts\python.exe"
if not defined runtime call :probe py.exe -3
if not defined runtime call :probe python.exe
if not defined runtime call :probe python3.exe
if not defined runtime for /d %%D in ("%LocalAppData%\Programs\Python\Python*" "%ProgramFiles%\Python*") do if exist "%%~fD\python.exe" call :probe "%%~fD\python.exe"
exit /b 0

:probe
if defined runtime exit /b 0
"%~1" %~2 -c "import sys, sqlite3; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if errorlevel 1 exit /b 1
set "runtime=%~1"
set "selector=%~2"
exit /b 0

:launch
"%runtime%" %selector% -B server.py --port 8768 --open
if not errorlevel 1 exit /b 0
echo The server stopped with an error. See the message above.
pause
exit /b 1

:extract
echo Right-click the project ZIP, choose Extract All, then open Launch.cmd in the extracted folder.
pause
exit /b 1

:manual_install
echo Install Python for Windows from https://www.python.org/downloads/windows/
echo Then close this window and double-click Launch.cmd again.
pause
exit /b 1
