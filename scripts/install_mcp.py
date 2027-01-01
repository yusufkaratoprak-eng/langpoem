"""Register the langpoem MCP server with Claude Desktop (and optionally Claude Code).

Claude Desktop starts local MCP servers as commands, so the entry runs the
`mcp-remote` bridge with npx, pointing at the HTTP server started by `make serve`.

    python scripts/install_mcp.py                 # add/update the Claude Desktop entry
    python scripts/install_mcp.py --claude-code   # also `claude mcp add --scope user ...`
    python scripts/install_mcp.py --remove        # remove the Claude Desktop entry

The script is idempotent: it only writes when something changes, keeps every other
key in the config, and backs the file up first. Set LANGPOEM_DESKTOP_CONFIG to use
a different config file (e.g. for testing).
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SERVER_NAME = "langpoem"
DEFAULT_URL = "http://{host}:{port}/mcp".format(
    host=os.environ.get("LANGPOEM_HOST", "127.0.0.1"),
    port=os.environ.get("LANGPOEM_PORT", "8000"),
)


def desktop_config_path():
    override = os.environ.get("LANGPOEM_DESKTOP_CONFIG")
    if override:
        return Path(override)
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    if system == "Windows":
        return Path(os.environ["APPDATA"]) / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def desktop_entry(url):
    npx = shutil.which("npx")
    if not npx:
        sys.exit("ERROR: npx not found. Install Node.js 18+ (run `make setup` / setup.bat) and try again.")
    return {"command": npx, "args": ["-y", "mcp-remote", url]}


def load_config(path):
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        sys.exit(f"ERROR: {path} is not valid JSON; fix it by hand first, nothing was changed.")
    if not isinstance(data, dict):
        sys.exit(f"ERROR: {path} does not contain a JSON object; nothing was changed.")
    return data


def save_config(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(path, backup)
        print(f"Backup written to {backup}")
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def install_desktop(url):
    path = desktop_config_path()
    data = load_config(path)
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        sys.exit(f"ERROR: 'mcpServers' in {path} is not an object; nothing was changed.")

    entry = desktop_entry(url)
    if servers.get(SERVER_NAME) == entry:
        print(f"Claude Desktop: '{SERVER_NAME}' is already configured in {path}. Nothing to do.")
        return False

    action = "Updated" if SERVER_NAME in servers else "Added"
    servers[SERVER_NAME] = entry
    save_config(path, data)
    print(f"Claude Desktop: {action} '{SERVER_NAME}' in {path}.")
    return True


def remove_desktop():
    path = desktop_config_path()
    data = load_config(path)
    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or SERVER_NAME not in servers:
        print(f"Claude Desktop: '{SERVER_NAME}' is not configured in {path}. Nothing to do.")
        return False
    del servers[SERVER_NAME]
    save_config(path, data)
    print(f"Claude Desktop: removed '{SERVER_NAME}' from {path}.")
    return True


def install_claude_code(url):
    claude = shutil.which("claude")
    if not claude:
        print("Claude Code: `claude` CLI not found, skipping.")
        return
    found = subprocess.run([claude, "mcp", "get", SERVER_NAME], capture_output=True, text=True)
    if found.returncode == 0:
        print(f"Claude Code: '{SERVER_NAME}' is already registered. Nothing to do.")
        return
    added = subprocess.run(
        [claude, "mcp", "add", "--scope", "user", "--transport", "http", SERVER_NAME, url],
        capture_output=True,
        text=True,
    )
    if added.returncode == 0:
        print(f"Claude Code: registered '{SERVER_NAME}' for all folders (user scope).")
    else:
        print(f"Claude Code: could not register '{SERVER_NAME}': {(added.stderr or added.stdout).strip()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=DEFAULT_URL, help=f"MCP endpoint (default {DEFAULT_URL})")
    parser.add_argument("--claude-code", action="store_true", help="also register the server with Claude Code")
    parser.add_argument("--remove", action="store_true", help="remove the Claude Desktop entry instead")
    args = parser.parse_args()

    if args.remove:
        changed = remove_desktop()
    else:
        changed = install_desktop(args.url)
        if args.claude_code:
            install_claude_code(args.url)

    if changed:
        print("Quit Claude Desktop completely (Cmd+Q / exit from the tray) and reopen it to apply the change.")
    if not args.remove:
        print("Keep `make serve` (or serve.bat) running so the clients can reach the agent.")


if __name__ == "__main__":
    main()
