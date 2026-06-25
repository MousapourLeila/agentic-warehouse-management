from __future__ import annotations

import json
import logging
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, MutableMapping, Optional


@dataclass
class LogEvent:
    """Canonical shape for structured log payloads."""

    event: str
    details: Mapping[str, Any] | None = None
    agent_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        base: dict[str, Any] = {"event": self.event}
        if self.agent_id:
            base["agent_id"] = self.agent_id
        if self.details:
            base["details"] = dict(self.details)
        return base


class JsonFormatter(logging.Formatter):
    """Simple JSON log formatter suitable for production and local debugging."""

    def format(self, record: logging.LogRecord) -> str:  # type: ignore[override]
        payload: MutableMapping[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Include structured payload if present
        payload_extra: dict[str, Any] = {}
        for key in ("event", "agent_id", "details", "context"):
            if hasattr(record, key):
                payload_extra[key] = getattr(record, key)

        # Merge extras under a dedicated key to avoid clobbering top-level fields
        if payload_extra:
            payload["extra"] = payload_extra

        # Attach exception info when available
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)


_configured = False


def _configure_root_logger() -> None:
    global _configured
    if _configured:
        return

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(handler)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    """Return a logger with JSON formatting configured once for the process."""
    _configure_root_logger()
    return logging.getLogger(name)


def log_event(
    logger: logging.Logger,
    *,
    level: int = logging.INFO,
    event: str,
    details: Optional[Mapping[str, Any]] = None,
    agent_id: str | None = None,
    msg: str | None = None,
    **context: Any,
) -> None:
    """Log a structured event with optional human-readable message.

    Example:
        log_event(
            logger,
            event="tool_call",
            agent_id="inventory_agent",
            details={"tool": "search_products"},
            msg="Calling tool",
        )
    """
    payload = LogEvent(event=event, details=details, agent_id=agent_id).to_dict()
    extra: dict[str, Any] = {**payload}
    if context:
        extra["context"] = context

    logger.log(level, msg or event, extra=extra)
