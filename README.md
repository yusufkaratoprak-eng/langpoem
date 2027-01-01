<p align="center">
  <img src="docs/logo.svg" alt="langpoem" width="360" />
</p>

<p align="center"><em>Write agent pipelines like verses — declare what you want, not how to wire it.</em></p>

langpoem is a thin, fluent wrapper around [LangGraph](https://github.com/langchain-ai/langgraph). The graph — nodes, edges, state — is still plain LangGraph underneath; langpoem's only job is to let you *write* a pipeline the way you'd write a short poem: one line per intent, no boilerplate.

```python
from langpoem import Ollama
from langpoem.agents import AppinsightAgent

if __name__ == "__main__":
    pipeline = (
        AppinsightAgent()
        .llm(Ollama())
        .text(
            "Hi, could you please check the issue reported under operation ID "
            "b7e4c1a0-3f5d-4e2b-9a6c-7d8e9f0a1b2c?"
        )
        .build()
        .run()
    )
```

That single chain configures the LLM, hands it the user's message, and runs the whole `extract_filters -> find_error -> open_ticket` graph. This exact example lives in [`examples/log_agent.py`](examples/log_agent.py) — run it with `python examples/log_agent.py`.

## How it fits together

```mermaid
flowchart LR
    U([Prompt]) --> LP[["langpoem<br/>fluent builder"]]
    LP --> LG{{"LangGraph<br/>StateGraph"}}
    LG -- "1 extract_filters" --> OL[("Ollama<br/>local LLM")]
    OL -. QueryFilters .-> LG
    LG -- "2 find_error" --> AI[("Application Insights<br/>KQL / REST")]
    AI -. log entry .-> LG
    LG -- "3 open_ticket" --> T([Ticket])

    classDef poem fill:#3b3fa1,color:#fff,stroke:#1c1f3d,stroke-width:1px
    classDef stategraph fill:#6f42c1,color:#fff,stroke:#3a2360,stroke-width:1px
    classDef ollama fill:#ff5fa8,color:#1a0d14,stroke:#c23f80,stroke-width:1px
    classDef appinsight fill:#0d9488,color:#fff,stroke:#0a6f66,stroke-width:1px
    classDef io fill:#1f2430,color:#f5f6fa,stroke:#3a4155,stroke-width:1px

    class U,T io
    class LP poem
    class LG stategraph
    class OL ollama
    class AI appinsight
```

- **langpoem** — the fluent builder (`.llm().text().build().run()`). The only layer application code (`app.py`, `examples/`) ever touches.
- **LangGraph** — the actual `StateGraph` langpoem builds and runs underneath, once, in `langpoem/agents/appinsight_agent.py`.
- **Ollama** — the local LLM the `extract_filters` node calls to turn free text into structured filters.
- **Application Insights** — the log source the `find_error` node queries, via KQL (remote) or an equivalent Python filter (local dummy data).
- **Front doors** — the same pipeline can be run once from the console (`app.py`, `examples/`) or kept up as a service (`langpoem/server.py`) that MCP clients and HTTP clients call; both go through `langpoem/service.py`. See [Two ways to run the agent](#two-ways-to-run-the-agent).

## Why Ollama?

- **Cost** — this is the main driver: cloud LLM bills scale with every call, and a lookup pipeline like this one gets called constantly. Running the model locally with Ollama keeps that cost at zero instead of letting it creep up with usage.
- **Private** — the prompt may contain operation/track identifiers, so nothing leaves the machine; no API key involved either.
- **Offline-capable** — a support-tooling pipeline should keep working during an incident even with restricted outbound network access.
- **Swappable** — `langpoem.Ollama` is a plain config object (`model`, `base_url`). Pointing it at a different local model, or replacing it with any object exposing `.invoke()`, doesn't touch pipeline code.
- **Configurable** — `OLLAMA_MODEL` / `OLLAMA_BASE_URL` in `.env` (default: `llama3.2` at `http://localhost:11434`).

## How a prompt becomes a KQL query

- **`extract_filters`** — sends the prompt to the LLM and asks it to pull out a `QueryFilters`:
  - `operation_id` — also called a *correlation id*; Application Insights treats them as the same value.
  - `track_id` — a custom, app-defined identifier (not a GUID).
  - `start_time` / `end_time` — if the prompt mentions a date or time range.
  - Nothing about the prompt's shape is hardcoded — whatever the LLM finds is what gets used downstream.
- **`find_error`** — turns those filters into an actual query:
  - locally (`APPINSIGHT_LOCAL=true`, the default) — filters the bundled dummy data in Python with the same rules.
  - remotely — `connector.build_kql(filters)` generates the KQL on the fly, e.g. `exceptions | where (operation_Id == '...' or operation_ParentId == '...') | order by timestamp desc | take 50`, or a `where timestamp >= datetime(...) and timestamp <= datetime(...)` clause for a time-range prompt, or `where tostring(customDimensions.trackId) == '...'` for a track id — combined depending on what the prompt actually contained.
  - the same time range is also sent as the REST API's `timespan` parameter, since Application Insights defaults it to the last 24h and intersects it with the KQL — an id/track-id-only lookup with no explicit time range would otherwise silently miss anything older than a day. `build_timespan()` widens that window automatically when the prompt didn't ask for a specific range.
- **`open_ticket`** — turns the matched log entry into a ticket, stored in an injected `TicketStore` — no shared global state; each pipeline run gets its own store unless you hand it one explicitly.

## Application Insights agent

Controlled via env vars (see `.env`):

- `APPINSIGHT_LOCAL` (default `true`) — use the bundled dummy data in `langpoem/agents/dummy_logs.py` instead of a live call. Set to `false` to query the real Application Insights REST API instead.
- `APPINSIGHT_APP_ID` / `APPINSIGHT_API_KEY` — required when `APPINSIGHT_LOCAL=false`.

## Project layout

```
langpoem/
├── app.py                    # console entry point: runs the pipeline once, renders the dashboard
├── examples/log_agent.py     # the fluent-builder example from the top of this README
├── langpoem/
│   ├── components.py         # Ollama (model + base_url from .env), SQLiteMemory
│   ├── dashboard.py          # rich-based terminal dashboard
│   ├── service.py            # transport-agnostic entry point: accepts only "?operationid: <id>, <prompt>", runs the agent
│   ├── server.py             # MCP server (/mcp) + REST API (/run, /tickets, /health) in one process
│   └── agents/
│       ├── appinsight_agent.py   # LangGraph StateGraph: extract_filters -> find_error -> open_ticket
│       ├── connector.py          # Application Insights connector (KQL over REST, or local filtering)
│       ├── dummy_logs.py         # sample exception telemetry used when APPINSIGHT_LOCAL=true
│       └── ticket_store.py       # in-memory ticket store
├── scripts/install_mcp.py    # registers the MCP server with Claude Desktop / Claude Code
├── Makefile                  # setup / run / serve / example / mcp-install / mcp-config (macOS, Linux)
├── setup.bat, run.bat, serve.bat, mcp-install.bat   # the same on Windows
└── requirements.txt
```

## Setup

Setup follows one rule for every prerequisite: **check first; if it is there, reuse it; if it is missing or too old, install the latest required version.** Running it again on a ready machine installs nothing.

### macOS / Linux

```bash
make setup   # Python 3.11+, venv, Python packages, Node.js 18+, .env
make run     # Ollama + model, then run the console app once
```

What `make setup` checks, in order:

1. **Python 3.11+** (required by the current langgraph / langchain-ollama). It looks for `python3.14` … `python3.11` and `python3`. If none is new enough, it installs `python@3.13` with Homebrew on macOS (on Linux it tells you what to install). Force a specific interpreter with `make setup PYTHON=/path/to/python3.x`.
2. **Virtual environment** in `.venv`. If an existing `.venv` was built with a Python older than 3.11, it is recreated.
3. **Python packages** from `requirements.txt`. Only missing or outdated packages are installed (checked with `pip install --dry-run`).
4. **Node.js 18+**, only needed so Claude Desktop can reach the MCP server (see below). If it is missing, the latest LTS is installed with Homebrew.
5. **`.env`**, created with defaults if it does not exist (an existing one is never overwritten).

`make run` and `make serve` then check **Ollama** (installed? running? if not, start it) and the **model** named in `.env` (`OLLAMA_MODEL`, default `llama3.2`): if `ollama show` does not find it, it is pulled; otherwise nothing is downloaded.

### Windows

```bat
setup.bat    :: same checks; installs Python 3.13 / Node.js LTS with winget when missing
run.bat      :: Ollama + model check, then the console app
serve.bat    :: Ollama + model check, then the MCP + REST server
```

> The `.bat` scripts mirror the Makefile logic but have not been tested on a Windows machine yet.

### Configuration (`.env`)

| Variable | Default | Meaning |
|----------|---------|---------|
| `OLLAMA_MODEL` | `llama3.2` | Model used for filter extraction; pulled automatically if missing |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server |
| `APPINSIGHT_LOCAL` | `true` | Use `dummy_logs.py` instead of the real Application Insights API |
| `APPINSIGHT_APP_ID` / `APPINSIGHT_API_KEY` | empty | Required when `APPINSIGHT_LOCAL=false` |
| `LANGPOEM_HOST` / `LANGPOEM_PORT` | `127.0.0.1` / `8000` | Where `make serve` listens |

## Two ways to run the agent

| | Console (`make run`, `make example`) | Service (`make serve`) |
|---|---|---|
| Lifetime | Runs once, prints the result, exits | Stays up until you stop it |
| Who calls it | You, from the terminal | MCP clients (Claude Code, Claude Desktop) and HTTP clients (Postman, curl) |
| Tickets | Gone when the process exits | Kept in memory for the server's lifetime (`GET /tickets`) |
| Best for | Trying things out, debugging the pipeline | Letting other tools, or Claude itself, use the agent |

The pipeline is the same in both cases; only the front door differs.

### Console

```bash
make run       # app.py: runs the sample query and renders the dashboard below
make example   # examples/log_agent.py: the fluent-builder example, prints filters + ticket
```

<p align="center">
  <img src="docs/dashboard-example.png" alt="langpoem dashboard example" width="640" />
</p>

### Service: MCP + REST

`make serve` (Windows: `serve.bat`) starts **one process** with two front doors to the same agent:

| Door | Address | Input |
|------|---------|-------|
| MCP (streamable HTTP) | `http://127.0.0.1:8000/mcp` | tool `run_agent(text)`, prompt `operationid(text)` |
| REST | `POST http://127.0.0.1:8000/run` | `{"text": "..."}` as JSON, or the text itself as a plain-text body |

Both take a **single string**, and there is exactly one trigger: the text must **start with `?operationid:`**.

```text
?operationid: 6a3fd8b2-9e21-4c3a-8f0d-1a2b3c4d5e6f, tell me the error
```

| Text | Result |
|------|--------|
| `?operationid: 6a3fd8b2-…, tell me the error` | Agent runs, ticket opened (`200`) |
| `?operationid: <unknown id>, tell me the error` | Agent runs, no log entry matches (`404 not_found`) |
| `what is the reason of operationid: 6a3fd8b2-…` | Not a command: agent **not** run (`404 not_found`) |
| `operationid: 6a3fd8b2-…, tell me the error` (no `?`) | Not a command: agent **not** run (`404 not_found`) |

- The trigger is case-insensitive and spaces around `:` are allowed (`?operationid : <id>, ...`).
- The id is **authoritative**: it always wins over whatever the LLM extracts, and the rest of the sentence is passed to the LLM as context.
- Ids may only contain letters, digits, `.`, `_` and `-`; anything else is rejected with `400` before it reaches a query.
- The console app (`make run`) is not affected by this rule; it still accepts free-form text.

#### REST (Postman / curl)

```bash
curl -X POST http://127.0.0.1:8000/run \
  -H "Content-Type: application/json" \
  -d '{"text": "?operationid: 6a3fd8b2-9e21-4c3a-8f0d-1a2b3c4d5e6f, tell me the error"}'
```

In Postman: `POST http://127.0.0.1:8000/run`, Body → raw → JSON, with the body above.

| Endpoint | Response |
|----------|----------|
| `POST /run` | `200` with `filters`, `log_entry` and `ticket`; `404` when the text is not a `?operationid:` command or no log entry matches; `400` for an invalid id; `500` if the agent fails (e.g. Ollama is down) |
| `GET /tickets` | Tickets opened since the server started |
| `GET /health` | Server status and whether Ollama is reachable (`503` if not) |

#### Automatic setup (Claude Desktop + Claude Code)

```bash
make mcp-install      # Windows: mcp-install.bat
```

`scripts/install_mcp.py` does the manual steps below for you:

- **Claude Desktop:** finds `claude_desktop_config.json` (macOS, Windows or Linux), backs it up, and adds or updates only the `mcpServers.langpoem` entry with the full `npx` path of your machine. Every other key is kept.
- **Claude Code:** if the `claude` CLI is installed and `langpoem` is not registered yet, runs `claude mcp add --scope user --transport http langpoem http://127.0.0.1:8000/mcp`.
- It is idempotent: running it again changes nothing. A config that is not valid JSON is left untouched.
- `make mcp-uninstall` (or `mcp-install.bat --remove`) removes the Claude Desktop entry again.

Then quit Claude Desktop completely and reopen it, and keep `make serve` running. The two sections below are the manual equivalent.

#### Claude Code

Register the server once; `--scope user` makes it available in every folder, not just the current one:

```bash
claude mcp add --scope user --transport http langpoem http://127.0.0.1:8000/mcp
```

Then, in any chat (a brand-new one included), type a message that starts with `?operationid:`. The server's MCP instructions and the tool description tell Claude to call `run_agent` with the message unchanged and summarise the result. Other phrasings come back as `404`, which Claude is told to show instead of guessing. You can also use the prompt as a slash command (`/mcp__langpoem__operationid`).

#### Claude Desktop

Claude Desktop starts local MCP servers as commands, so it reaches this HTTP server through the [`mcp-remote`](https://www.npmjs.com/package/mcp-remote) bridge. That is why setup checks for Node.js: the bridge runs with `npx`. `make mcp-config` prints the entry with the full `npx` path of your machine; add it to `claude_desktop_config.json` (Settings → Developer → Edit Config), merging it into an existing `mcpServers` block if there is one:

```json
{
  "mcpServers": {
    "langpoem": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://127.0.0.1:8000/mcp"]
    }
  }
}
```

Quit Claude Desktop completely and reopen it. In every case, `make serve` must be running for MCP clients to reach the agent.

## Sample data

With `APPINSIGHT_LOCAL=true`, the agent searches `langpoem/agents/dummy_logs.py`. Ids are matched against both `operation_Id` and `operation_ParentId`:

| Operation Id | Parent Id | Endpoint | Error | Severity | Track Id |
|---|---|---|---|---|---|
| `6a3fd8b2-9e21-4c3a-8f0d-1a2b3c4d5e6f` | `1f2e3d4c-5b6a-4798-8c9d-0a1b2c3d4e5f` | POST /api/orders | NullReferenceException at OrderService.Process | ERROR (3) | TRK-1001 |
| `b7e4c1a0-3f5d-4e2b-9a6c-7d8e9f0a1b2c` | `2c3d4e5f-6a7b-48c9-9d0e-1f2a3b4c5d6e` | POST /api/payments | SqlTimeoutException at PaymentRepository.Save | CRITICAL (4) | TRK-1002 |
| `f1a2b3c4-d5e6-4f7a-8b9c-0d1e2f3a4b5c` | `3d4e5f6a-7b8c-49d0-8e1f-2a3b4c5d6e7f` | GET /api/inventory | HttpRequestException at InventoryClient.GetStock | WARNING (2) | TRK-1003 |

Any other id returns `404 not_found`.

## Known limitations

- **Duplicate tickets:** every successful run opens a new ticket, even when an open ticket already exists for the same operation id.
- **In-memory tickets:** tickets live only as long as the process; restarting `make serve` clears them.
- **Small-model hallucinations:** a small local model can invent filters it was not given. Track ids that do not appear in the text are discarded, and the `?operationid:` id always wins, but the console app's free-form prompts can still pick up a wrong time range.
- **Local only:** the server binds to `127.0.0.1` and has no authentication. Do not expose it on a network as is.
- **Windows scripts** are untested.

## Status

langpoem itself — the fluent builder over LangGraph — is meant to be reused for more than one agent. Right now only `langpoem/agents/appinsight_agent.py` is actually built out; it can be run from the console or served over MCP and REST. It's intentionally left open for more agents and contributors to build on top of the same pattern.
