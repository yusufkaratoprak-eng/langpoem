"""Transport-agnostic entry point shared by the MCP tool and the HTTP API.

Both front doors call `run_agent()`, so the agent behaves the same whether it is
invoked from an MCP client or from Postman / curl.
"""

import dataclasses
import re
import threading

from .agents import TicketStore, run

# "?operationid : 53534535, please check this" -> ("53534535", "please check this")
# The leading "?" or "/" is optional, and so is the space around ":".
COMMAND_PATTERN = re.compile(
    r"^\s*[?/]?\s*operation[\s_-]?id\s*[:=]\s*(?P<id>[^\s,;]+)\s*[,;]?\s*(?P<prompt>.*)$",
    re.IGNORECASE | re.DOTALL,
)
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

# One store for the lifetime of the server, so tickets from every call can be listed.
STORE = TicketStore()
_STORE_LOCK = threading.Lock()


class AgentInputError(ValueError):
    """The request itself is invalid (bad or missing input)."""


def parse_command(text):
    """Split a "?operationid : <id>, <prompt>" command into (operation_id, prompt).

    Text that is not in that form comes back as (None, text).
    """
    match = COMMAND_PATTERN.match(text or "")
    if not match:
        return None, (text or "").strip()
    return match.group("id"), match.group("prompt").strip()


def _build_text(operation_id, prompt):
    if not operation_id:
        return prompt
    if prompt:
        return f"Operation ID: {operation_id}. {prompt}"
    return f"Please check the issue reported under operation ID {operation_id}."


def _jsonable(value):
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    return value


def run_agent(text):
    """Run the AppInsight ticket pipeline on one input string.

    `text` is either "?operationid : <id>, <prompt sentence>" or a plain sentence
    (the LLM then looks for an operation id / track id / time range in it).
    Returns a JSON-serialisable result.
    """
    operation_id, prompt = parse_command(text)

    if operation_id and not SAFE_ID_PATTERN.match(operation_id):
        raise AgentInputError("operation_id may only contain letters, digits, '.', '_' and '-'.")
    if not operation_id and not prompt:
        raise AgentInputError("Send a text such as '?operationid : <id>, <prompt sentence>'.")

    agent_text = _build_text(operation_id, prompt)
    with _STORE_LOCK:
        pipeline = run(agent_text, store=STORE, operation_id=operation_id)

    return {
        "status": "ticket_opened",
        "input": {"text": text, "operation_id": operation_id, "prompt": prompt},
        "filters": _jsonable(pipeline.filters),
        "log_entry": pipeline.log_entry,
        "ticket": pipeline.ticket,
    }


def list_tickets():
    return STORE.all()
