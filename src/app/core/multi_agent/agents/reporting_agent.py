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

AGENT_ID = "reporting_agent"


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
            "agent": "reporting",
            "details": {"tool": tool, "input": args},
        },
    )
    state = append_trace(
        state,
        {
            "type": "tool_result",
            "agent": "reporting",
            "details": {"tool": tool, "output_preview": _preview(result)},
        },
    )
    return state


async def reporting_node(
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
            "agent": "reporting",
            "details": {"workflow": workflow},
        },
    )

    try:
        if workflow in {"operations_report", "simple_reporting", "rebalance_inventory"}:
            state, shared = await _handle_operations_report(state, shared, mcp_client)
    except Exception as exc:
        log_event(
            logger,
            event="reporting_error",
            agent_id=AGENT_ID,
            details={"error": str(exc)},
            msg="Reporting agent failed.",
        )
        state = accumulate_error(state, f"Reporting agent error: {exc}")

    envelope = AgentMessage.create(
        sender="reporting",
        recipient="orchestrator",
        intent=f"reporting.{workflow}",
        payload={"shared_context_delta": {"reporting": shared.get("reporting")}},
    )
    state = append_message(state, envelope)

    return {**state, "shared_context": shared}


async def _handle_operations_report(
    state: OrchestratorState,
    shared: Dict[str, Any],
    mcp_client: WarehouseMCPClient,
) -> tuple[OrchestratorState, Dict[str, Any]]:
    """Collect utilization and low-stock data via MCP tools (SQLite or Cloud SQL)."""
    from app.persistence.db import database_backend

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
        for warehouse in warehouses:
            wid = warehouse.get("id") if isinstance(warehouse, dict) else None
            if wid is None:
                continue
            summary_args = {"warehouse_id": int(wid)}
            summary_raw = await _call_with_timeout(
                mcp_client, "get_warehouse_summary", summary_args
            )
            summary = _parse_tool_result(summary_raw)
            summaries[str(wid)] = summary
            state = _trace_tool_activity(
                state,
                tool="get_warehouse_summary",
                args=summary_args,
                result=summary,
            )

    reporting_ctx = dict(shared.get("reporting") or {})
    reporting_ctx["warehouses"] = warehouses
    reporting_ctx["warehouse_summaries"] = summaries
    reporting_ctx["data_source"] = database_backend()

    shared["reporting"] = reporting_ctx
    return state, shared

