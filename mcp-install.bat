@echo off
setlocal

:: Adds the langpoem MCP server to Claude Desktop (and Claude Code, if installed).
:: Pass --remove to take it out of Claude Desktop again.

if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe scripts\install_mcp.py --claude-code %*
) else (
    py -3 scripts\install_mcp.py --claude-code %*
)
pause
