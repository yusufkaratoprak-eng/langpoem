@echo off
setlocal enabledelayedexpansion

:: langgraph / langchain-ollama need Python 3.11+. If none is found,
:: Python 3.13 is installed with winget.
set "PY_OK=import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
set "DEFAULT_MODEL=llama3.2"
set READY=1

:: ── Python ────────────────────────────────────────────────────────────────────
echo [1/5] Checking Python 3.11+...
set "PY="
for %%C in ("py -3.14" "py -3.13" "py -3.12" "py -3.11" "python") do (
    if not defined PY (
        %%~C -c "!PY_OK!" >nul 2>&1
        if not errorlevel 1 set "PY=%%~C"
    )
)

if not defined PY (
    echo No Python 3.11+ found. Installing Python 3.13 with winget...
    winget install -e --id Python.Python.3.13 --silent --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo ERROR: Failed to install Python. Please install Python 3.11+ from https://www.python.org
        pause
        exit /b 1
    )
    set READY=0
    rem PATH is not refreshed in this window, so look in the default install folders.
    if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe""
    if not defined PY if exist "%ProgramFiles%\Python313\python.exe" set "PY="%ProgramFiles%\Python313\python.exe""
    if not defined PY (
        echo Python was installed. Please open a new terminal and run setup.bat again.
        pause
        exit /b 1
    )
)
echo Using !PY!

:: ── Virtual environment ───────────────────────────────────────────────────────
echo [2/5] Checking virtual environment...
if exist .venv (
    .venv\Scripts\python.exe -c "!PY_OK!" >nul 2>&1
    if errorlevel 1 (
        echo .venv uses an unsupported Python, recreating it...
        rmdir /s /q .venv
    )
)

if exist .venv (
    echo .venv already exists, skipping creation.
) else (
    !PY! -m venv .venv
    if errorlevel 1 (
        echo ERROR: Virtual environment could not be created.
        pause
        exit /b 1
    )
    set READY=0
)

:: ── Dependencies ──────────────────────────────────────────────────────────────
echo [3/5] Checking dependencies...
.venv\Scripts\python.exe -m pip install --dry-run -r requirements.txt 2>nul | findstr /b /c:"Would install" >nul
if errorlevel 1 (
    echo All dependencies are already installed.
) else (
    echo Installing missing or outdated dependencies...
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 (
        echo ERROR: Failed to install dependencies.
        pause
        exit /b 1
    )
    set READY=0
)

:: ── Node.js (only for Claude Desktop, via the mcp-remote bridge) ──────────────
echo [4/5] Checking Node.js 18+ for Claude Desktop...
set "NODE_MAJOR=0"
for /f "delims=" %%V in ('node -p "process.versions.node.split('.')[0]" 2^>nul') do set "NODE_MAJOR=%%V"
if !NODE_MAJOR! geq 18 (
    for /f "delims=" %%V in ('node --version') do echo Node.js %%V is already installed.
) else (
    echo Node.js 18+ not found. Installing the latest LTS with winget...
    winget install -e --id OpenJS.NodeJS.LTS --silent --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo WARNING: Failed to install Node.js. Install the LTS from https://nodejs.org to use Claude Desktop.
    ) else (
        echo Node.js installed. Open a new terminal so npx is on PATH.
        set READY=0
    )
)

:: ── .env ──────────────────────────────────────────────────────────────────────
echo [5/5] Checking .env file...
if exist .env (
    echo .env file already exists.
) else (
    > .env (
        echo OLLAMA_MODEL=%DEFAULT_MODEL%
        echo OLLAMA_BASE_URL=http://localhost:11434
        echo.
        echo APPINSIGHT_LOCAL=true
        echo APPINSIGHT_APP_ID=
        echo APPINSIGHT_API_KEY=
    )
    echo .env file created.
    set READY=0
)

echo.
if "!READY!"=="1" (
    echo Everything is already installed. You can run run.bat.
) else (
    echo Setup complete! You can now run run.bat.
)
echo.
pause
