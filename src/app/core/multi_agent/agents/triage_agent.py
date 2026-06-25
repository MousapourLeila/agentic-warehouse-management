from __future__ import annotations

import json
from typing import Any, Dict

from app.integrations import LLMClient, WarehouseMCPClient, get_logger, log_event

from app.core.multi_agent.message_protocol import (
    AgentMessage,
    OrchestratorState,
    append_message,
    append_trace,
)


logger = get_logger(__name__)

AGENT_ID = "triage_agent"


TRIAGE_PROMPT = """You are a routing classifier for a warehouse management assistant.

The user will send a natural language request about inventory, orders, or reporting.

Your task is to classify:
- high-level intent
- specific workflow (when applicable)

You MUST respond with a single JSON object only, no extra text, with this shape:
{{
  "intent": "inventory" | "fulfillment" | "reporting" | "mixed" | "unknown",
  "workflow": "restock_low_stock" | "process_pending_orders" | "operations_report" | "rebalance_inventory" | "simple_inventory" | "simple_fulfillment" | "simple_reporting" | "unknown",
  "confidence": 0.0-1.0,
  "notes": "short reasoning to help downstream agents"
}}

Guidance:
- If the user asks to "check low stock and then create restocking orders", use workflow "restock_low_stock".
- If the user asks to "process all pending orders" or "create shipments" across orders, use "process_pending_orders".
- If the user asks for a combined utilization + backlog + shipment status view, use "operations_report".
- If the user asks to rebalance inventory across warehouses, use "rebalance_inventory".
- Otherwise, pick a simple_* workflow matching the primary intent.

User request:
{user_request}
"""


def triage_node(state: OrchestratorState, *, llm_client: LLMClient) -> OrchestratorState:
    user_request = (state.get("user_request") or "").strip()
    if not user_request:
        return state

    log_event(
        logger,
        event="agent_triggered",
        agent_id=AGENT_ID,
        details={"workflow": state.get("workflow"), "intent": state.get("intent")},
    )

    messages = [
        {
            "role": "system",
            "content": "You are a strict JSON classifier. Respond with JSON only.",
        },
        {
            "role": "user",
            "content": TRIAGE_PROMPT.format(user_request=user_request),
        },
    ]
    resp = llm_client.chat(messages=messages, temperature=0.0, agent_id=AGENT_ID)
    content = (resp.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    raw = content.strip()

    triage: Dict[str, Any] = {
        "intent": "unknown",
        "workflow": "unknown",
        "confidence": 0.0,
        "notes": "",
    }
    try:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            triage_obj = json.loads(raw[start : end + 1])
            if isinstance(triage_obj, dict):
                triage.update(
                    {
                        "intent": str(triage_obj.get("intent", triage["intent"])),
                        "workflow": str(triage_obj.get("workflow", triage["workflow"])),
                        "confidence": float(triage_obj.get("confidence", 0.0)),
                        "notes": str(triage_obj.get("notes", "")),
                    }
                )
    except Exception as exc:  # best-effort; fall back to unknown
        log_event(
            logger,
            event="triage_parse_error",
            agent_id=AGENT_ID,
            details={"error": str(exc), "raw": raw[:300]},
        )

    log_event(logger, event="triage_result", agent_id=AGENT_ID, details=triage)

    state = append_trace(
        state,
        {
            "type": "triage",
            "agent": "triage",
            "details": triage,
        },
    )

    envelope = AgentMessage.create(
        sender="triage",
        recipient="orchestrator",
        intent=f"triage.{triage['workflow']}",
        payload={"triage": triage, "user_request": user_request},
        confidence=float(triage.get("confidence") or 0.0),
    )
    state = append_message(state, envelope)

    return {
        **state,
        "intent": triage["intent"],
        "workflow": triage["workflow"],
    }

