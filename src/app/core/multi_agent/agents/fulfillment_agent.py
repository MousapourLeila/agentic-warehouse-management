from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Dict, List

from app.integrations import WarehouseMCPClient, get_logger, log_event

from app.core.multi_agent.message_protocol import (
    AgentMessage,
    OrchestratorState,
    append_message,
    append_trace,
    accumulate_error,
)
logger = get_logger(__name__)

AGENT_ID = "fulfillment_agent"


async def _call_with_timeout(
    client: WarehouseMCPClient,
    tool: str,
    args: Dict[str, Any],
    timeout: float = 20.0,
) -> Dict[str, Any]:
    return await asyncio.wait_for(
        client.call_tool(tool, args, agent_id=AGENT_ID), timeout=timeout
    )


def _parse_tool_result(result: Dict[str, Any]) -> Any:
    items = result.get("content") or []
    if not items:
        return None
    first = items[0] if isinstance(items, list) else items
    if not isinstance(first, dict):
        return first
    text = first.get("text")
    if not text:
        return first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}


def _preview(value: Any, limit: int = 300) -> str:
    text = str(value)
    return text[:limit]


def _trace_tool_activity(
    state: OrchestratorState,
    *,
    tool: str,
    args: Dict[str, Any],
    result: Any,
) -> OrchestratorState:
    state = append_trace(
        state,
        {
            "type": "tool_call",
            "agent": "fulfillment",
            "details": {"tool": tool, "input": args},
        },
    )
    state = append_trace(
        state,
        {
            "type": "tool_result",
            "agent": "fulfillment",
            "details": {"tool": tool, "output_preview": _preview(result)},
        },
    )
    return state


def _extract_order_ids(user_request: str) -> List[int]:
    matches = re.findall(r"\border(?:\s+id)?\s*#?\s*(\d+)\b", user_request, flags=re.I)
    if not matches:
        # Fallback for simple comma-separated IDs in the request.
        matches = re.findall(r"\b(\d{1,9})\b", user_request)
    seen: set[int] = set()
    order_ids: List[int] = []
    for raw in matches:
        oid = int(raw)
        if oid <= 0 or oid in seen:
            continue
        seen.add(oid)
        order_ids.append(oid)
    return order_ids[:20]


async def fulfillment_node(
    state: OrchestratorState,
    *,
    mcp_client: WarehouseMCPClient,
) -> OrchestratorState:
    workflow = state.get("workflow") or "unknown"
    shared = dict(state.get("shared_context") or {})

    log_event(
        logger,
        event="agent_triggered",
        agent_id=AGENT_ID,
        details={"workflow": workflow},
    )

    state = append_trace(
        state,
        {
            "type": "agent",
            "agent": "fulfillment",
            "details": {"workflow": workflow},
        },
    )

    try:
        if workflow == "restock_low_stock":
            state, shared = await _handle_restock_orders(state, shared, mcp_client)
        elif workflow == "process_pending_orders":
            state, shared = await _handle_process_pending_orders(
                state, shared, mcp_client
            )
        else:
            # For simple fulfillment we rely on the LLM in the final aggregate stage
            # plus the existing MCP tools, so keep this conservative.
            pass
    except Exception as exc:
        log_event(
            logger,
            event="fulfillment_error",
            agent_id=AGENT_ID,
            details={"error": str(exc)},
            msg="Fulfillment agent failed.",
        )
        state = accumulate_error(state, f"Fulfillment agent error: {exc}")

    envelope = AgentMessage.create(
        sender="fulfillment",
        recipient="orchestrator",
        intent=f"fulfillment.{workflow}",
        payload={"shared_context_delta": {"fulfillment": shared.get("fulfillment")}},
    )
    state = append_message(state, envelope)

    return {**state, "shared_context": shared}


async def _handle_restock_orders(
    state: OrchestratorState,
    shared: Dict[str, Any],
    mcp_client: WarehouseMCPClient,
) -> tuple[OrchestratorState, Dict[str, Any]]:
    """Turn inventory restock plan into concrete orders."""
    inventory_ctx = shared.get("inventory") or {}
    plan: List[Dict[str, Any]] = inventory_ctx.get("restock_plan") or []

    created_orders: List[Dict[str, Any]] = []
    for item in plan:
        try:
            product_id = int(item["product_id"])
            quantity = int(item["order_quantity"])
            destination = f"warehouse:{item['warehouse_id']}"
        except Exception:
            continue

        args = {"product_id": product_id, "quantity": quantity, "destination": destination}
        res = await _call_with_timeout(
            mcp_client,
            "create_order",
            args,
        )
        parsed = _parse_tool_result(res)
        created_orders.append({"request": item, "result": parsed})
        state = _trace_tool_activity(
            state,
            tool="create_order",
            args=args,
            result=parsed,
        )

    fulfillment_ctx = dict(shared.get("fulfillment") or {})
    fulfillment_ctx["restock_orders"] = created_orders
    shared["fulfillment"] = fulfillment_ctx
    return state, shared


async def _handle_process_pending_orders(
    state: OrchestratorState,
    shared: Dict[str, Any],
    mcp_client: WarehouseMCPClient,
) -> tuple[OrchestratorState, Dict[str, Any]]:
    """Process pending orders with concrete actions when order ids are available."""
    user_request = state.get("user_request") or ""
    order_ids = _extract_order_ids(user_request)
    warehouses_raw = await _call_with_timeout(mcp_client, "list_warehouses", {})
    warehouses = _parse_tool_result(warehouses_raw)
    state = _trace_tool_activity(
        state,
        tool="list_warehouses",
        args={},
        result=warehouses,
    )

    default_warehouse_id = None
    if isinstance(warehouses, list) and warehouses:
        first = warehouses[0]
        if isinstance(first, dict) and first.get("id") is not None:
            default_warehouse_id = int(first["id"])

    processed: List[Dict[str, Any]] = []
    if order_ids and default_warehouse_id is not None:
        for order_id in order_ids:
            status_args = {"order_id": order_id, "status": "processing"}
            status_raw = await _call_with_timeout(
                mcp_client, "update_order_status", status_args
            )
            status_result = _parse_tool_result(status_raw)
            state = _trace_tool_activity(
                state,
                tool="update_order_status",
                args=status_args,
                result=status_result,
            )

            shipment_args = {"order_id": order_id, "warehouse_id": default_warehouse_id}
            shipment_raw = await _call_with_timeout(
                mcp_client, "record_shipment", shipment_args
            )
            shipment_result = _parse_tool_result(shipment_raw)
            state = _trace_tool_activity(
                state,
                tool="record_shipment",
                args=shipment_args,
                result=shipment_result,
            )

            processed.append(
                {
                    "order_id": order_id,
                    "warehouse_id": default_warehouse_id,
                    "status_update": status_result,
                    "shipment": shipment_result,
                }
            )

    fulfillment_ctx = dict(shared.get("fulfillment") or {})
    fulfillment_ctx["processed_orders"] = processed
    if not order_ids:
        fulfillment_ctx.setdefault("notes", []).append(
            "No explicit order IDs were provided and the MCP toolset has no list_orders endpoint; provide order IDs to execute concrete status updates and shipment creation."
        )
    elif default_warehouse_id is None:
        fulfillment_ctx.setdefault("notes", []).append(
            "No warehouse was available to create shipments."
        )
    shared["fulfillment"] = fulfillment_ctx
    return state, shared

