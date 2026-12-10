"""One process, two front doors for the same agent.

- MCP (streamable HTTP) at  http://<host>:<port>/mcp
    tool   `run_agent(text)`
    prompt `operationid(text)`  -> shows up as a slash command in MCP clients
- REST for Postman / curl
    POST /run       {"text": "?operationid: <id>, <prompt sentence>"}   (or the same as a plain-text body)

The agent only runs for a text that starts with "?operationid:". Anything else
gets a 404 (`not_found`) and the agent is not run.
    GET  /tickets   tickets opened since the server started
    GET  /health    server + Ollama status

Start it with `make serve` (or `python -m langpoem.server`).
"""

import json
import logging
import os

import anyio
import requests
from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import Ollama
from .service import TRIGGER, AgentInputError, NotTriggeredError, list_tickets, run_agent

logger = logging.getLogger("langpoem.server")

HOST = os.environ.get("LANGPOEM_HOST", "127.0.0.1")
PORT = int(os.environ.get("LANGPOEM_PORT", "8000"))

server = MCPServer(
    name="langpoem",
    instructions=(
        "langpoem runs an Application Insights agent that finds the exception for an "
        f"operation id and opens a ticket for it. Whenever a user message starts with '{TRIGGER}' "
        "(in any conversation, even a brand-new one with no other context), call `run_agent` "
        "right away with the user's whole message unchanged as `text`, then summarise the "
        "error and the ticket. For any other message that asks about an operation id, also pass "
        "it unchanged: the server answers 404 without running the agent, and you should show "
        "that 404 to the user instead of guessing an answer."
    ),
)


def _ollama_status():
    cfg = Ollama()
    try:
        requests.get(cfg.base_url, timeout=2).raise_for_status()
        return {"reachable": True, "model": cfg.model, "base_url": cfg.base_url}
    except requests.RequestException as exc:
        return {"reachable": False, "model": cfg.model, "base_url": cfg.base_url, "error": str(exc)}


async def _run(text):
    # The pipeline is synchronous (LLM + HTTP calls); keep it off the event loop.
    return await anyio.to_thread.run_sync(lambda: run_agent(text))


# ── MCP ─────────────────────────────────────────────────────────────────────────

@server.tool(
    name="run_agent",
    description=(
        f"Find the Application Insights exception for an operation id and open a ticket for it. "
        f"Use it whenever the user's message starts with '{TRIGGER}', e.g. "
        f"'{TRIGGER} 6a3fd8b2-9e21-4c3a-8f0d-1a2b3c4d5e6f, tell me the error'. "
        "Pass the user's whole message unchanged as `text`. Only text that starts with "
        f"'{TRIGGER}' runs the agent; anything else returns status 404 (not_found), "
        "which must be shown to the user as is."
    ),
)
async def run_agent_tool(text: str) -> dict:
    try:
        return await _run(text)
    except NotTriggeredError as exc:
        return {"status": "not_found", "http_status": 404, "error": str(exc)}
    except AgentInputError as exc:
        return {"status": "error", "http_status": 400, "error": str(exc)}
    except ValueError as exc:  # no matching log entry
        return {"status": "not_found", "http_status": 404, "error": str(exc)}


@server.prompt(
    name="operationid",
    description=f"Run the langpoem agent, e.g. text = '{TRIGGER} 6a3fd8b2-9e21-4c3a-8f0d-1a2b3c4d5e6f, tell me the error'",
)
def operationid_prompt(text: str) -> str:
    args = json.dumps({"text": text}, ensure_ascii=False)
    return (
        f"Call the `run_agent` tool of the langpoem server with these arguments: {args}. "
        "Then summarise the matched log entry and the opened ticket for the user."
    )


# ── REST (Postman / curl) ───────────────────────────────────────────────────────

@server.custom_route("/run", methods=["POST"])
async def run_endpoint(request: Request) -> JSONResponse:
    # Accepts {"text": "..."} as JSON, or the text itself as a plain-text body.
    raw = (await request.body()).decode("utf-8", errors="replace")
    text = raw
    if "json" in request.headers.get("content-type", "") or raw.lstrip().startswith("{"):
        try:
            body = json.loads(raw)
        except ValueError:
            return JSONResponse({"status": "error", "error": "Body is not valid JSON."}, status_code=400)
        if not isinstance(body, dict) or not isinstance(body.get("text"), str):
            return JSONResponse({"status": "error", "error": f'Send {{"text": "{TRIGGER} <id>, <prompt>"}}.'}, status_code=400)
        text = body["text"]

    try:
        result = await _run(text)
    except NotTriggeredError as exc:
        return JSONResponse({"status": "not_found", "error": str(exc)}, status_code=404)
    except AgentInputError as exc:
        return JSONResponse({"status": "error", "error": str(exc)}, status_code=400)
    except ValueError as exc:  # no matching log entry
        return JSONResponse({"status": "not_found", "error": str(exc)}, status_code=404)
    except Exception as exc:  # e.g. Ollama unreachable
        logger.exception("Agent run failed")
        return JSONResponse({"status": "error", "error": str(exc)}, status_code=500)
    return JSONResponse(result)


@server.custom_route("/tickets", methods=["GET"])
async def tickets_endpoint(request: Request) -> JSONResponse:
    return JSONResponse({"tickets": list_tickets()})


@server.custom_route("/health", methods=["GET"])
async def health_endpoint(request: Request) -> JSONResponse:
    ollama = await anyio.to_thread.run_sync(_ollama_status)
    return JSONResponse({"status": "ok", "ollama": ollama}, status_code=200 if ollama["reachable"] else 503)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ollama = _ollama_status()
    if ollama["reachable"]:
        logger.info("Ollama reachable at %s (model %s)", ollama["base_url"], ollama["model"])
    else:
        logger.warning("Ollama not reachable at %s: agent calls will fail until it is up", ollama["base_url"])
    logger.info("MCP endpoint:  http://%s:%s/mcp", HOST, PORT)
    logger.info("REST endpoint: POST http://%s:%s/run", HOST, PORT)
    server.run("streamable-http", host=HOST, port=PORT)


if __name__ == "__main__":
    main()
