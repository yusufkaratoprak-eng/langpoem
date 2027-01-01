VENV_DIR := .venv
VENV_PYTHON := $(VENV_DIR)/bin/python
VENV_PIP := $(VENV_DIR)/bin/pip
OLLAMA_URL := http://localhost:11434
DEFAULT_MODEL := llama3.2

# langgraph / langchain-ollama need Python 3.11+. If no suitable Python is
# found, setup installs BREW_PYTHON with Homebrew (macOS).
MIN_PY := 3.11
MIN_PY_TUPLE := 3, 11
BREW_PYTHON := python@3.13
BREW_PYTHON_BIN := python3.13
# Override with `make setup PYTHON=/path/to/python3.x` to force a specific one.
PYTHON ?=
PYTHON_CANDIDATES := $(PYTHON) python3.14 python3.13 python3.12 python3.11 python3
PY_OK := import sys; sys.exit(0 if sys.version_info >= ($(MIN_PY_TUPLE)) else 1)

# Node.js is only needed so Claude Desktop can reach the MCP server through the
# `mcp-remote` bridge (npx). If it is missing or too old, setup installs the
# current LTS with Homebrew (the `node` formula tracks the latest LTS).
MIN_NODE := 18
MCP_URL := http://127.0.0.1:8000/mcp

.PHONY: help setup ollama run serve example mcp-install mcp-uninstall mcp-config clean

help:
	@echo "Targets:"
	@echo "  make setup  - check/install Python $(MIN_PY)+, venv, packages, Node.js $(MIN_NODE)+, .env"
	@echo "  make run    - ensure Ollama and the model are available, then run the app"
	@echo "  make serve  - start the agent as an MCP server (/mcp) + REST API (POST /run)"
	@echo "  make example - run examples/log_agent.py (the fluent-builder example)"
	@echo "  make mcp-install - add the MCP server to Claude Desktop + Claude Code automatically"
	@echo "  make mcp-uninstall - remove it from Claude Desktop"
	@echo "  make mcp-config - print the Claude Desktop config entry for the MCP server"
	@echo "  make clean  - remove the venv and __pycache__ directories"

setup:
	@set -e; READY=1; \
	echo "[1/5] Checking Python $(MIN_PY)+..."; \
	PY=""; \
	for c in $(PYTHON_CANDIDATES); do \
		if command -v $$c >/dev/null 2>&1 && $$c -c '$(PY_OK)' 2>/dev/null; then \
			PY=$$(command -v $$c); break; \
		fi; \
	done; \
	if [ -z "$$PY" ]; then \
		if [ "$$(uname)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then \
			echo "No Python $(MIN_PY)+ found. Installing $(BREW_PYTHON) with Homebrew..."; \
			brew install $(BREW_PYTHON); \
			PY="$$(brew --prefix $(BREW_PYTHON))/bin/$(BREW_PYTHON_BIN)"; \
			READY=0; \
		else \
			echo "ERROR: Python $(MIN_PY)+ not found. Install it (e.g. sudo apt install python3.13) and re-run."; \
			exit 1; \
		fi; \
	fi; \
	echo "Using $$PY ($$($$PY --version))"; \
	echo "[2/5] Checking virtual environment..."; \
	if [ -d $(VENV_DIR) ] && ! $(VENV_PYTHON) -c '$(PY_OK)' 2>/dev/null; then \
		echo ".venv uses an unsupported Python, recreating it..."; \
		rm -rf ./$(VENV_DIR); \
	fi; \
	if [ -d $(VENV_DIR) ]; then \
		echo ".venv already exists, skipping creation."; \
	else \
		$$PY -m venv $(VENV_DIR); \
		READY=0; \
	fi; \
	echo "[3/5] Checking dependencies..."; \
	if $(VENV_PIP) install --dry-run -r requirements.txt 2>/dev/null | grep -q '^Would install'; then \
		echo "Installing missing or outdated dependencies..."; \
		$(VENV_PIP) install -r requirements.txt; \
		READY=0; \
	else \
		echo "All dependencies are already installed."; \
	fi; \
	echo "[4/5] Checking Node.js $(MIN_NODE)+ (for Claude Desktop via mcp-remote)..."; \
	NODE_MAJOR=$$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0); \
	if [ "$$NODE_MAJOR" -ge $(MIN_NODE) ] && command -v npx >/dev/null 2>&1; then \
		echo "Node.js $$(node --version) is already installed."; \
	elif [ "$$(uname)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then \
		echo "Node.js $(MIN_NODE)+ not found. Installing the latest LTS with Homebrew..."; \
		if brew list node >/dev/null 2>&1; then brew upgrade node; else brew install node; fi; \
		READY=0; \
	else \
		echo "WARNING: Node.js $(MIN_NODE)+ not found. Install the LTS from https://nodejs.org to use Claude Desktop."; \
	fi; \
	echo "[5/5] Checking .env file..."; \
	if [ -f .env ]; then \
		echo ".env file already exists."; \
	else \
		printf 'OLLAMA_MODEL=%s\nOLLAMA_BASE_URL=%s\n\nAPPINSIGHT_LOCAL=true\nAPPINSIGHT_APP_ID=\nAPPINSIGHT_API_KEY=\n' "$(DEFAULT_MODEL)" "$(OLLAMA_URL)" > .env; \
		echo ".env file created."; \
		READY=0; \
	fi; \
	echo ""; \
	if [ "$$READY" = "1" ]; then \
		echo "Everything is already installed. You can run 'make run'."; \
	else \
		echo "Setup complete! You can now run 'make run'."; \
	fi

ollama:
	@set -e; \
	echo "Checking Ollama..."; \
	if ! command -v ollama >/dev/null 2>&1; then \
		echo "Ollama not found. Installing..."; \
		if [ "$$(uname)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then \
			brew install ollama; \
		else \
			curl -fsSL https://ollama.com/install.sh | sh; \
		fi; \
	fi; \
	if curl -s $(OLLAMA_URL) >/dev/null 2>&1; then \
		echo "Ollama is already running."; \
	else \
		echo "Starting Ollama..."; \
		nohup ollama serve >/tmp/ollama.log 2>&1 & \
		i=0; until curl -s $(OLLAMA_URL) >/dev/null 2>&1; do \
			i=$$((i+1)); \
			if [ $$i -ge 30 ]; then echo "ERROR: Ollama did not start, see /tmp/ollama.log"; exit 1; fi; \
			sleep 1; \
		done; \
		echo "Ollama is running."; \
	fi; \
	MODEL=""; \
	if [ -f .env ]; then MODEL=$$(sed -n 's/^OLLAMA_MODEL=//p' .env | tail -n 1 | tr -d '\r'); fi; \
	MODEL=$${MODEL:-$(DEFAULT_MODEL)}; \
	if ollama show "$$MODEL" >/dev/null 2>&1; then \
		echo "Model $$MODEL is already available."; \
	else \
		echo "Model $$MODEL not found. Pulling it..."; \
		ollama pull "$$MODEL"; \
	fi

run: ollama
	@if [ ! -d $(VENV_DIR) ]; then \
		echo "Virtual environment not found. Please run 'make setup' first."; \
		exit 1; \
	fi
	@if [ ! -f .env ]; then \
		echo ".env file not found. Please run 'make setup' first."; \
		exit 1; \
	fi
	@set -a; . ./.env; set +a; $(VENV_PYTHON) app.py

serve: ollama
	@if [ ! -d $(VENV_DIR) ] || [ ! -f .env ]; then \
		echo "Virtual environment or .env not found. Please run 'make setup' first."; \
		exit 1; \
	fi
	@set -a; . ./.env; set +a; $(VENV_PYTHON) -m langpoem.server

example: ollama
	@if [ ! -d $(VENV_DIR) ] || [ ! -f .env ]; then \
		echo "Virtual environment or .env not found. Please run 'make setup' first."; \
		exit 1; \
	fi
	@set -a; . ./.env; set +a; $(VENV_PYTHON) examples/log_agent.py

mcp-install:
	@python3 scripts/install_mcp.py --claude-code

mcp-uninstall:
	@python3 scripts/install_mcp.py --remove

mcp-config:
	@echo "Add this to claude_desktop_config.json (Claude Desktop > Settings > Developer > Edit Config),"
	@echo "merging it into an existing \"mcpServers\" block if there is one, then restart Claude Desktop."
	@echo "'make serve' must be running."
	@echo ""
	@printf '{\n  "mcpServers": {\n    "langpoem": {\n      "command": "%s",\n      "args": ["-y", "mcp-remote", "$(MCP_URL)"]\n    }\n  }\n}\n' "$$(command -v npx || echo npx)"

clean:
	rm -rf ./$(VENV_DIR)
	find . -type d -name __pycache__ -exec rm -rf {} +
