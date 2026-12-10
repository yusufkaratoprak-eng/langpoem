"""Transport-agnostic entry point shared by the MCP tool and the HTTP API.

Both front doors call `run_agent()`, so the agent behaves the same whether it is
invoked from an MCP client or from Postman / curl.

The service only reacts to one trigger: a text that STARTS with "?operationid:".

    "?operationid: 6a3fd8b2-..., tell me the error"   -> runs the agent
    "what is the reason of operationid: 6a3fd8b2-..."  -> 404, agent not run
"""

import dataclasses
import re
import threading

from .agents import TicketStore, run

TRIGGER = "?operationid:"

# "?operationid: <id>, <prompt>" -> id + prompt. Case-insensitive; spaces around
# ":" are allowed, but the text must start with "?operationid".
COMMAND_PATTERN = re.compile(
    r"^\s*\?operationid\s*:\s*(?P<id>[^\s,;]+)\s*[,;]?\s*(?P<prompt>.*)$",
    re.IGNORECASE | re.DOTALL,
)
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

# One store for the lifetime of the server, so tickets from every call can be listed.
STORE = TicketStore()
_STORE_LOCK = threading.Lock()


class AgentInputError(ValueError):
    """The trigger is there but its content is invalid (e.g. a bad operation id)."""


class NotTriggeredError(LookupError):
    """The text does not start with "?operationid:"; the agent is not run."""


def parse_command(text):
    """Split "?operationid: <id>, <prompt>" into (operation_id, prompt).

    Raises NotTriggeredError when the text does not start with the trigger.
    """
    match = COMMAND_PATTERN.match(text or "")
    if not match:
        raise NotTriggeredError(
            f"Not a langpoem command. Start the message with '{TRIGGER} <id>, <prompt sentence>'."
        )
    return match.group("id"), match.group("prompt").strip()


def _build_text(operation_id, prompt):
    if prompt:
        return f"Operation ID: {operation_id}. {prompt}"
    return f"Please check the issue reported under operation ID {operation_id}."


def _jsonable(value):
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    return value


def run_agent(text):
    """Run the AppInsight ticket pipeline for a "?operationid: <id>, <prompt>" text.

    Raises NotTriggeredError for any other text, AgentInputError for an invalid id,
    and ValueError when no log entry matches. Returns a JSON-serialisable result.
    """
    operation_id, prompt = parse_command(text)
    if not SAFE_ID_PATTERN.match(operation_id):
        raise AgentInputError("operation_id may only contain letters, digits, '.', '_' and '-'.")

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
