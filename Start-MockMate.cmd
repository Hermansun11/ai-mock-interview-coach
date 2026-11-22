@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if errorlevel 1 goto failed

if not exist "requirements.txt" goto extract_first
if not exist "app.py" goto extract_first
if not exist "scripts\windows_web_app.py" goto extract_first

set "mockmate_python=.venv\Scripts\python.exe"
set "mockmate_check=import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 12), (3, 13)) and sys.maxsize > 2**32 else 1)"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
if exist "%mockmate_python%" (
    "%mockmate_python%" -I -c "%mockmate_check%" >nul 2>&1
    if not errorlevel 1 goto dependencies
)

call :find_python
if errorlevel 1 goto python_missing
echo Preparing MockMate with %mockmate_base%...
%mockmate_base% -m venv .venv
if errorlevel 1 goto failed

:dependencies
"%mockmate_python%" -c "import streamlit, keyring, openai, pydantic, pypdf, docx" >nul 2>&1
if errorlevel 1 (
    echo Installing MockMate dependencies...
    "%mockmate_python%" -m pip install -r requirements.txt "streamlit>=1.67,<1.68" "keyring>=25.7,<26"
    if errorlevel 1 goto failed
)

echo Starting MockMate at http://127.0.0.1:8501
"%mockmate_python%" -m streamlit run scripts\windows_web_app.py --server.address=127.0.0.1 --browser.serverAddress=127.0.0.1 --server.port=8501 --server.headless=false --server.fileWatcherType=none
if errorlevel 1 goto failed
exit /b 0

:extract_first
echo MockMate files are missing from this folder.
echo In File Explorer, right-click project2.zip and choose Extract All.
echo Open the extracted folder, then double-click Start-MockMate.cmd there.
goto stop

:python_missing
echo MockMate needs a 64-bit Python 3.12 or 3.13 installation.
echo Select the Windows installer from python.org, install it, then double-click Start-MockMate.cmd again.
echo https://www.python.org/downloads/release/python-31317/
start "" "https://www.python.org/downloads/release/python-31317/"
goto stop

:failed
echo MockMate could not start. Review the message above.

:stop
pause
exit /b 1

:find_python
set "mockmate_base="
for %%V in (3.12 3.13) do (
    py.exe -%%V -I -c "%mockmate_check%" >nul 2>&1
    if not errorlevel 1 (
        set "mockmate_base=py.exe -%%V"
        exit /b 0
    )
)
for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do (
    if /i not "%%P"=="%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" (
        "%%P" -I -c "%mockmate_check%" >nul 2>&1
        if not errorlevel 1 (
            set mockmate_base="%%P"
            exit /b 0
        )
    )
)
exit /b 1
