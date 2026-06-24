from __future__ import annotations

import dataclasses
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, TypedDict


IsoTimestamp = str

AgentName = Literal["orchestrator", "triage", "inventory", "fulfillment", "reporting"]


def _now_iso() -> IsoTimestamp:
    return datetime.now(tz=timezone.utc).isoformat()


@dataclass
class AgentMessage:
    """Envelope for inter‑agent communication."""

    id: str
    sender: AgentName
    recipient: AgentName
    intent: str
    confidence: float
    timestamp: IsoTimestamp
    payload: Dict[str, Any]
    error: str | None = None

    @classmethod
    def create(
        cls,
        *,
        sender: AgentName,
        recipient: AgentName,
        intent: str,
        payload: Dict[str, Any] | None = None,
        confidence: float = 1.0,
        error: str | None = None,
    ) -> "AgentMessage":
        return cls(
            id=str(uuid.uuid4()),
            sender=sender,
            recipient=recipient,
            intent=intent,
            confidence=max(0.0, min(1.0, confidence)),
            timestamp=_now_iso(),
            payload=payload or {},
            error=error,
        )

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


class TraceEvent(TypedDict, total=False):
    type: Literal["triage", "agent", "tool_call", "tool_result", "error"]
    agent: AgentName
    at: IsoTimestamp
    details: Dict[str, Any]


class OrchestratorState(TypedDict, total=False):
    """Shared LangGraph state used by the orchestrator and all agents."""

    user_request: str
    intent: str
    workflow: str
    shared_context: Dict[str, Any]
    messages: List[Dict[str, Any]]
    trace: List[TraceEvent]
    error: str | None
    final_answer: str | None
    max_hops: int
    hops: int
    trace_id: str


def init_state(user_request: str) -> OrchestratorState:
    trace_id = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return {
        "user_request": user_request,
        "intent": "unknown",
        "workflow": "unknown",
        "shared_context": {},
        "messages": [],
        "trace": [],
        "error": None,
        "final_answer": None,
        "max_hops": 8,
        "hops": 0,
        "trace_id": trace_id,
    }


def append_trace(state: OrchestratorState, event: TraceEvent) -> OrchestratorState:
    trace = list(state.get("trace") or [])
    event.setdefault("at", _now_iso())
    trace.append(event)
    return {**state, "trace": trace}


def append_message(state: OrchestratorState, message: AgentMessage) -> OrchestratorState:
    messages = list(state.get("messages") or [])
    messages.append(message.to_dict())
    return {**state, "messages": messages}


def accumulate_error(state: OrchestratorState, message: str) -> OrchestratorState:
    existing = (state.get("error") or "").strip()
    if existing:
        combined = f"{existing} | {message}"
    else:
        combined = message
    return {**state, "error": combined}

