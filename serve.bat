@echo off
setlocal

:: Starts the agent as an MCP server (http://127.0.0.1:8000/mcp) plus a REST API
:: (POST http://127.0.0.1:8000/run). Run setup.bat once before this.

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

for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do (
    set "%%A=%%B"
)
if not defined OLLAMA_MODEL set "OLLAMA_MODEL=llama3.2"

curl -s http://localhost:11434 >nul 2>&1
if errorlevel 1 (
    echo Ollama is not running. Run run.bat once, or start it with "ollama serve".
    pause
    exit /b 1
)

ollama show %OLLAMA_MODEL% >nul 2>&1
if errorlevel 1 (
    echo Model %OLLAMA_MODEL% not found. Pulling it...
    ollama pull %OLLAMA_MODEL%
)

echo.
echo To use this server from Claude Desktop, add this to claude_desktop_config.json
echo (Settings ^> Developer ^> Edit Config), then restart Claude Desktop:
echo.
echo {
echo   "mcpServers": {
echo     "langpoem": {
echo       "command": "npx",
echo       "args": ["-y", "mcp-remote", "http://127.0.0.1:8000/mcp"]
echo     }
echo   }
echo }
echo.

.venv\Scripts\python.exe -m langpoem.server
