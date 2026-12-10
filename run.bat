@echo off
setlocal enabledelayedexpansion

set "OLLAMA_URL=http://localhost:11434"
set "DEFAULT_MODEL=llama3.2"

:: ── Project Check ─────────────────────────────────────────────────────────────
if not exist .venv (
    echo Virtual environment not found. Please run setup.bat first.
    pause
    exit /b 1
)

if not exist .env (
    echo .env file not found. Please run setup.bat first.
    pause
    exit /b 1
)

:: Load .env (skips blank lines and # comments, keeps "=" inside values)
for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do (
    set "%%A=%%B"
)
if not defined OLLAMA_MODEL set "OLLAMA_MODEL=%DEFAULT_MODEL%"

:: ── Ollama Check ──────────────────────────────────────────────────────────────
echo Checking Ollama...

where ollama >nul 2>&1
if errorlevel 1 (
    echo Ollama not found. Installing...
    winget install -e --id Ollama.Ollama --silent --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo ERROR: Failed to install Ollama. Please install manually from https://ollama.com
        pause
        exit /b 1
    )
    echo Ollama installed. If the next step fails, open a new terminal and run run.bat again.
)

curl -s %OLLAMA_URL% >nul 2>&1
if not errorlevel 1 (
    echo Ollama is already running.
    goto check_model
)

echo Starting Ollama...
start "" /b ollama serve
set /a WAITED=0

:wait_loop
timeout /t 1 >nul
curl -s %OLLAMA_URL% >nul 2>&1
if not errorlevel 1 goto ollama_ready
set /a WAITED+=1
if !WAITED! geq 30 (
    echo ERROR: Ollama did not start within 30 seconds.
    pause
    exit /b 1
)
goto wait_loop

:ollama_ready
echo Ollama is running.

:: ── Model Check ───────────────────────────────────────────────────────────────
:check_model
ollama show %OLLAMA_MODEL% >nul 2>&1
if errorlevel 1 (
    echo Model %OLLAMA_MODEL% not found. Pulling it...
    ollama pull %OLLAMA_MODEL%
    if errorlevel 1 (
        echo ERROR: Failed to pull model %OLLAMA_MODEL%.
        pause
        exit /b 1
    )
) else (
    echo Model %OLLAMA_MODEL% is already available.
)

:: ── Run App ───────────────────────────────────────────────────────────────────
.venv\Scripts\python.exe app.py
if errorlevel 1 (
    echo ERROR: Application failed to run.
    pause
    exit /b 1
)

pause
