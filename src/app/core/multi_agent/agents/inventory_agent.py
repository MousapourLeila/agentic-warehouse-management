from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

from app.integrations import WarehouseMCPClient, get_logger, log_event

from app.core.multi_agent.message_protocol import (
    AgentMessage,
    OrchestratorState,
    append_message,
    append_trace,
    accumulate_error,
)
logger = get_logger(__name__)

AGENT_ID = "inventory_agent"


async def _call_with_timeout(
    client: WarehouseMCPClient,
    tool: str,
    args: Dict[str, Any],
    timeout: float = 20.0,
) -> Dict[str, Any]:
    return await asyncio.wait_for(
        client.call_tool(tool, args, agent_id=AGENT_ID), timeout=timeout
    )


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
            "agent": "inventory",
            "details": {"tool": tool, "input": args},
        },
    )
    state = append_trace(
        state,
        {
            "type": "tool_result",
            "agent": "inventory",
            "details": {"tool": tool, "output_preview": _preview(result)},
        },
    )
    return state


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


async def inventory_node(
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
            "agent": "inventory",
            "details": {"workflow": workflow},
        },
    )

    try:
        if workflow in {"restock_low_stock", "simple_inventory"}:
            state, shared = await _handle_low_stock(state, shared, mcp_client)
        elif workflow == "rebalance_inventory":
            state, shared = await _handle_rebalance(state, shared, mcp_client)
        else:
            # Fallback: just list warehouses and summaries
            state, shared = await _handle_simple_inventory_overview(
                state, shared, mcp_client
            )
    except Exception as exc:
        log_event(
            logger,
            event="inventory_error",
            agent_id=AGENT_ID,
            details={"error": str(exc)},
            msg="Inventory agent failed.",
        )
        state = accumulate_error(state, f"Inventory agent error: {exc}")

    envelope = AgentMessage.create(
        sender="inventory",
        recipient="orchestrator",
        intent=f"inventory.{workflow}",
        payload={"shared_context_delta": {"inventory": shared.get("inventory")}},
    )
    state = append_message(state, envelope)

    return {**state, "shared_context": shared}


async def _handle_low_stock(
    state: OrchestratorState,
    shared: Dict[str, Any],
    mcp_client: WarehouseMCPClient,
) -> tuple[OrchestratorState, Dict[str, Any]]:
    """Collect low‑stock items across warehouses and build a restock plan."""
    args: Dict[str, Any] = {}
    result = await _call_with_timeout(mcp_client, "get_low_stock_report", args)
    data = _parse_tool_result(result)
    state = _trace_tool_activity(
        state,
        tool="get_low_stock_report",
        args=args,
        result=data,
    )

    inventory_ctx = dict(shared.get("inventory") or {})
    inventory_ctx["low_stock_report"] = data

    # Build a naive restock plan: bring each product to 2x reorder threshold.
    restock_plan: list[Dict[str, Any]] = []
    items = data or []
    if isinstance(items, dict):
        items = items.get("items") or items.get("products") or []
    for item in items:
        try:
            product_id = int(item.get("product_id"))
            product_name = item.get("product_name")
            warehouse_id = int(item.get("warehouse_id"))
            quantity = int(item.get("quantity"))
            threshold = int(item.get("reorder_threshold"))
        except Exception:
            continue
        target = threshold * 2
        to_order = max(0, target - quantity)
        if to_order <= 0:
            continue
        restock_plan.append(
            {
                "product_id": product_id,
                "product_name": product_name,
                "warehouse_id": warehouse_id,
                "current_quantity": quantity,
                "reorder_threshold": threshold,
                "target_quantity": target,
                "order_quantity": to_order,
            }
        )

    inventory_ctx["restock_plan"] = restock_plan
    shared["inventory"] = inventory_ctx
    return state, shared


async def _handle_rebalance(
    state: OrchestratorState,
    shared: Dict[str, Any],
    mcp_client: WarehouseMCPClient,
) -> tuple[OrchestratorState, Dict[str, Any]]:
    """Compute a simple even‑distribution rebalance plan across warehouses."""
    # For simplicity we call get_low_stock_report without warehouse_id and treat
    # it as a cross‑warehouse inventory snapshot.
    args: Dict[str, Any] = {}
    result = await _call_with_timeout(mcp_client, "get_low_stock_report", args)
    data = _parse_tool_result(result)
    state = _trace_tool_activity(
        state,
        tool="get_low_stock_report",
        args=args,
        result=data,
    )

    inventory_ctx = dict(shared.get("inventory") or {})
    inventory_ctx["rebalance_source_snapshot"] = data

    # A proper rebalance would need the full per‑warehouse quantities.
    # Here we construct a placeholder structure that downstream agents can use
    # and the LLM can still explain meaningfully.
    rebalance_plan = {
        "strategy": "even_distribution",
        "note": "Concrete per‑warehouse moves should be computed by the MCP server or a dedicated optimizer.",
    }
    inventory_ctx["rebalance_plan"] = rebalance_plan
    shared["inventory"] = inventory_ctx

    return state, shared


async def _handle_simple_inventory_overview(
    state: OrchestratorState,
    shared: Dict[str, Any],
    mcp_client: WarehouseMCPClient,
) -> tuple[OrchestratorState, Dict[str, Any]]:
    """Fallback inventory behavior: list warehouses and basic summaries."""
    list_args: Dict[str, Any] = {}
    result = await _call_with_timeout(mcp_client, "list_warehouses", list_args)
    warehouses = _parse_tool_result(result)
    state = _trace_tool_activity(
        state,
        tool="list_warehouses",
        args=list_args,
        result=warehouses,
    )

    summaries: Dict[str, Any] = {}
    if isinstance(warehouses, list):
        for w in warehouses:
            wid = w.get("id") if isinstance(w, dict) else None
            if wid is None:
                continue
            summary_args = {"warehouse_id": int(wid)}
            res = await _call_with_timeout(
                mcp_client, "get_warehouse_summary", summary_args
            )
            parsed = _parse_tool_result(res)
            summaries[str(wid)] = parsed
            state = _trace_tool_activity(
                state,
                tool="get_warehouse_summary",
                args=summary_args,
                result=parsed,
            )

    inventory_ctx = dict(shared.get("inventory") or {})
    inventory_ctx["warehouses"] = warehouses
    inventory_ctx["summaries"] = summaries
    shared["inventory"] = inventory_ctx
    return state, shared

