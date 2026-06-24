from __future__ import annotations

from typing import Any

from warehouse.common import LLMClient, WarehouseMCPClient, get_logger

from warehouse.orchestrator.agents.fulfillment_agent import fulfillment_node
from warehouse.orchestrator.agents.inventory_agent import inventory_node
from warehouse.orchestrator.agents.reporting_agent import reporting_node
from warehouse.orchestrator.agents.triage_agent import triage_node
from warehouse.orchestrator.message_protocol import (
    OrchestratorState,
    accumulate_error,
    append_trace,
    init_state,
)


logger = get_logger(__name__)


def _bump_hops(state: OrchestratorState, node_name: str) -> OrchestratorState:
    hops = int(state.get("hops") or 0) + 1
    max_hops = int(state.get("max_hops") or 8)
    state = {**state, "hops": hops}
    state = append_trace(
        state,
        {
            "type": "agent",
            "agent": "orchestrator",
            "details": {"event": "node_enter", "node": node_name, "hops": hops},
        },
    )
    if hops > max_hops:
        state = append_trace(
            state,
            {
                "type": "error",
                "agent": "orchestrator",
                "details": {"event": "max_hops_exceeded", "hops": hops, "max_hops": max_hops},
            },
        )
        state = accumulate_error(
            state,
            f"Routing safety stop: max_hops exceeded ({hops}>{max_hops}).",
        )
    return state


def _hop_limit_exceeded(state: OrchestratorState) -> bool:
    return int(state.get("hops") or 0) > int(state.get("max_hops") or 8)


def _route_after_triage(state: OrchestratorState) -> str:
    if _hop_limit_exceeded(state):
        return "aggregate"
    workflow = (state.get("workflow") or "unknown").lower()
    intent = (state.get("intent") or "unknown").lower()

    if workflow == "restock_low_stock":
        return "inventory"
    if workflow == "process_pending_orders":
        return "fulfillment"
    if workflow == "operations_report":
        return "reporting"
    if workflow == "rebalance_inventory":
        return "inventory"

    if intent == "inventory":
        return "inventory"
    if intent == "fulfillment":
        return "fulfillment"
    if intent == "reporting":
        return "reporting"

    return "aggregate"


def _route_after_inventory(state: OrchestratorState) -> str:
    if _hop_limit_exceeded(state):
        return "aggregate"
    workflow = (state.get("workflow") or "unknown").lower()
    if workflow == "restock_low_stock":
        return "fulfillment"
    if workflow == "rebalance_inventory":
        return "reporting"
    return "aggregate"


def _route_after_fulfillment(state: OrchestratorState) -> str:
    if _hop_limit_exceeded(state):
        return "aggregate"
    return "aggregate"


def _route_after_reporting(state: OrchestratorState) -> str:
    if _hop_limit_exceeded(state):
        return "aggregate"
    return "aggregate"


def _aggregate_node(state: OrchestratorState, *, llm_client: LLMClient) -> OrchestratorState:
    """Turn shared context + trace into a final answer."""
    user_request = state.get("user_request") or ""
    shared = state.get("shared_context") or {}
    messages = state.get("messages") or []
    trace = state.get("trace") or []
    error = state.get("error") or ""

    # Keep the aggregation prompt compact but structured.
    from json import dumps

    try:
        context_json = dumps(
            {"shared_context": shared, "messages": messages, "trace": trace},
            default=str,
        )
    except Exception:
        context_json = str({"shared_context": shared, "messages": messages, "trace": trace})

    prompt = (
        "You are a senior warehouse operations assistant.\n\n"
        "You receive structured context and a trace of how several specialist agents "
        "handled the user's request. Use this to answer clearly.\n\n"
        f"User request:\n{user_request}\n\n"
        f"Structured context and trace (JSON):\n{context_json}\n\n"
        "Requirements:\n"
        "- Provide a concise but comprehensive answer.\n"
        "- Call out important metrics (capacities, counts, low‑stock items) if present.\n"
        "- If some operations were placeholders or not fully executed, state that "
        "transparently and describe what would happen in a full deployment.\n"
    )
    if error:
        prompt += f"\nKnown errors or limitations during execution: {error}\n"

    messages = [{"role": "user", "content": prompt}]
    resp = llm_client.chat(messages=messages, temperature=0.2)
    content = (resp.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    final = content.strip()

    state = append_trace(
        state,
        {
            "type": "agent",
            "agent": "orchestrator",
            "details": {"event": "aggregate_complete", "preview": final[:200]},
        },
    )
    return {**state, "final_answer": final}


def create_orchestrator_graph(
    *,
    llm_client: LLMClient,
    mcp_client: WarehouseMCPClient,
):
    """Build the LangGraph orchestrator graph."""
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(OrchestratorState)

    def triage_fn(s: OrchestratorState, *_: Any) -> OrchestratorState:
        s = _bump_hops(s, "triage")
        if _hop_limit_exceeded(s):
            return s
        return triage_node(s, llm_client=llm_client)

    async def inventory_fn(s: OrchestratorState, *_: Any) -> OrchestratorState:
        s = _bump_hops(s, "inventory")
        if _hop_limit_exceeded(s):
            return s
        return await inventory_node(s, mcp_client=mcp_client)

    async def fulfillment_fn(s: OrchestratorState, *_: Any) -> OrchestratorState:
        s = _bump_hops(s, "fulfillment")
        if _hop_limit_exceeded(s):
            return s
        return await fulfillment_node(s, mcp_client=mcp_client)

    async def reporting_fn(s: OrchestratorState, *_: Any) -> OrchestratorState:
        s = _bump_hops(s, "reporting")
        if _hop_limit_exceeded(s):
            return s
        return await reporting_node(s, mcp_client=mcp_client)

    def aggregate_fn(s: OrchestratorState, *_: Any) -> OrchestratorState:
        s = _bump_hops(s, "aggregate")
        return _aggregate_node(s, llm_client=llm_client)

    graph.add_node("triage", triage_fn)
    graph.add_node("inventory", inventory_fn)
    graph.add_node("fulfillment", fulfillment_fn)
    graph.add_node("reporting", reporting_fn)
    graph.add_node("aggregate", aggregate_fn)

    graph.add_edge(START, "triage")
    graph.add_conditional_edges(
        "triage",
        _route_after_triage,
        {
            "inventory": "inventory",
            "fulfillment": "fulfillment",
            "reporting": "reporting",
            "aggregate": "aggregate",
        },
    )
    graph.add_conditional_edges(
        "inventory",
        _route_after_inventory,
        {
            "fulfillment": "fulfillment",
            "reporting": "reporting",
            "aggregate": "aggregate",
        },
    )
    graph.add_conditional_edges(
        "fulfillment",
        _route_after_fulfillment,
        {"aggregate": "aggregate"},
    )
    graph.add_conditional_edges(
        "reporting",
        _route_after_reporting,
        {"aggregate": "aggregate"},
    )
    graph.add_edge("aggregate", END)

    return graph.compile()


async def run_orchestrator(
    user_request: str,
    *,
    llm_client: LLMClient,
    mcp_client: WarehouseMCPClient,
) -> OrchestratorState:
    """Entry point for running the orchestrator for a single request."""
    from copy import deepcopy

    graph = create_orchestrator_graph(llm_client=llm_client, mcp_client=mcp_client)
    initial = init_state(user_request)
    # Record initial event
    initial = append_trace(
        initial,
        {
            "type": "agent",
            "agent": "orchestrator",
            "details": {"event": "start", "user_request": user_request},
        },
    )
    result = await graph.ainvoke(deepcopy(initial))
    return result

