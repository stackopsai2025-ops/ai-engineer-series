"""Week 11 (finished): logs a machine can read.

One event is one line of JSON. A person can read it, and so can a search tool: "show me every
agent_call for CUST-002 that cost more than 2 cents".

The most important rule of logging: NEVER write down what the customer typed, what the agent
answered, or any key. Logs get copied to other systems and read by more people than the database.
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone

# Field names we never write down. Their value is replaced, so you can see the field existed.
SENSITIVE = {"message", "answer", "question", "reason", "api_key", "x-api-key", "authorization",
             "password", "token", "secret", "key"}


def redact(value):
    """A copy of a dictionary with the sensitive values hidden, also inside nested dictionaries."""
    if isinstance(value, dict):
        return {k: "[hidden]" if str(k).lower() in SENSITIVE else redact(v) for k, v in value.items()}
    return value


def build_log_line(event: str, fields: dict, now: str | None = None) -> str:
    """One JSON line: the time, the event name, then the fields (with the sensitive ones hidden)."""
    record = {"time": now or datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event}
    record.update(redact(fields))
    return json.dumps(record, default=str)


LOGGER = logging.getLogger("agent")


def setup_logging() -> None:
    """Send our log lines to the console (stdout). Safe to call more than once."""
    if any(getattr(h, "_agent_handler", False) for h in LOGGER.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler._agent_handler = True
    handler.setFormatter(logging.Formatter("%(message)s"))
    LOGGER.addHandler(handler)
    LOGGER.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
    LOGGER.propagate = False


def log_event(event: str, **fields) -> None:
    LOGGER.info(build_log_line(event, fields))
