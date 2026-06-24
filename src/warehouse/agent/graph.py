"""
Plan-then-execute warehouse agent using LangGraph.

Flow: PLAN (LLM produces multi-step plan) -> EXECUTE (run each step in order) -> AGGREGATE (LLM summarizes).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Literal, Optional, TypedDict

from warehouse.common import LLMClient, WarehouseMCPClient, get_logger, log_event


logger = get_logger(__name__)
MAX_TOOL_RETRIES = 2

# Allowed step names the planner can emit
ALLOWED_PLAN_STEPS = [
    "list_warehouses",
    "get_warehouse_summaries",
    "get_low_stock_reports",
    "check_inventory",
    "aggregate",
]

PLAN_PROMPT = """You are a warehouse analytics planner. The user will ask a question about warehouses, inventory, or products.

Your job is to output a JSON object with:
- "reasoning": short explanation of why these steps answer the user
- "plan": JSON array of steps

Use ONLY these step names (exactly as written):
- list_warehouses       (get all warehouses first; required before any per-warehouse step)
- get_warehouse_summaries  (get capacity/utilization for each warehouse)
- get_low_stock_reports    (products below reorder threshold)
- check_inventory         (stock levels per warehouse)
- aggregate             (must be last: summarize and answer the user)

Example for "How are my warehouses doing?":
{"reasoning":"Need warehouse list, then per-warehouse summaries, then final synthesis.","plan":["list_warehouses", "get_warehouse_summaries", "aggregate"]}

Example for full picture:
{"reasoning":"Need both utilization and stock risk signals before final answer.","plan":["list_warehouses", "get_warehouse_summaries", "get_low_stock_reports", "check_inventory", "aggregate"]}

User request:
{{user_query}}

Return ONLY valid JSON, no markdown or prose."""

AGGREGATE_PROMPT = """You are a warehouse analyst. Use the collected data below to answer the user's question in clear, natural language. Include specific numbers (capacity, utilization, counts) and product/warehouse names when available.

Collected data (JSON):
{collected_json}

User question:
{user_query}

If some data is missing or an error occurred, say so and give the best answer you can with what is available. Write your answer in one concise paragraph."""

MEMORY_AWARE_PLANNER_CONTEXT = """
Recent conversation turns (oldest -> newest):
{recent_turns}

Previously collected data from the immediate prior turn (JSON):
{prior_collected_json}

Use this context to resolve references like "those products", "that warehouse", or "same one as before".
If the prior context is not enough, include steps that fetch missing data.
"""


class AgentState(TypedDict, total=False):
    user_query: str
    plan: List[str]
    step_index: int
    collected: Dict[str, Any]
    final_answer: Optional[str]
    error: Optional[str]
    recent_turns: List[Dict[str, str]]
    prior_collected: Dict[str, Any]
    planner_reasoning: Optional[str]


def _parse_tool_result(result: Dict[str, Any]) -> Any:
    """Extract { ok, data } from MCP tool result content. Raises on error envelope."""
    items = result.get("content") or []
    if not items:
        raise ValueError("Tool returned no content")
    first = items[0] if isinstance(items, list) else items
    if not isinstance(first, dict):
        raise ValueError("Tool content is not a dict")
    text = first.get("text", "")
    if not text:
        raise ValueError("Tool returned empty text")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}
    if not isinstance(payload, dict):
        return payload
    if payload.get("ok") is False:
        err = payload.get("error") or {}
        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        raise RuntimeError(f"Tool error: {msg}")
    return payload.get("data")


async def _call_tool_with_retries(
    *,
    mcp_client: WarehouseMCPClient,
    tool_name: str,
    arguments: Dict[str, Any],
    max_retries: int = MAX_TOOL_RETRIES,
) -> Dict[str, Any]:
    """Call an MCP tool with retries and structured logging."""
    last_exc: Exception | None = None
    total_attempts = max_retries + 1
    for attempt in range(1, total_attempts + 1):
        log_event(
            logger,
            event="tool_call_attempt",
            details={
                "tool_name": tool_name,
                "arguments": arguments,
                "attempt": attempt,
                "max_attempts": total_attempts,
            },
        )
        try:
            result = await mcp_client.call_tool(tool_name, arguments)
            log_event(
                logger,
                event="tool_call_attempt_success",
                details={
                    "tool_name": tool_name,
                    "attempt": attempt,
                },
            )
            return result
        except Exception as exc:
            last_exc = exc
            log_event(
                logger,
                event="tool_call_attempt_error",
                details={
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "attempt": attempt,
                    "max_attempts": total_attempts,
                    "error": str(exc),
                },
            )
            if attempt <= max_retries:
                log_event(
                    logger,
                    event="tool_call_retry",
                    details={
                        "tool_name": tool_name,
                        "next_attempt": attempt + 1,
                    },
                )
    assert last_exc is not None
    raise last_exc


def _plan_node(state: AgentState, *, llm_client: LLMClient) -> AgentState:
    """Produce a multi-step plan from the user query."""
    user_query = (state.get("user_query") or "").strip()
    if not user_query:
        return {
            **state,
            "plan": ["list_warehouses", "get_warehouse_summaries", "aggregate"],
            "step_index": 0,
            "collected": {},
        }

    recent_turns = state.get("recent_turns") or []
    turns_text = (
        "\n".join(
            [
                f"- User: {t.get('user', '')}\n  Assistant: {t.get('assistant', '')}"
                for t in recent_turns
            ]
        )
        if recent_turns
        else "(none)"
    )
    prior_collected = state.get("prior_collected") or {}
    try:
        prior_collected_json = json.dumps(prior_collected, ensure_ascii=False)[:2500]
    except Exception:
        prior_collected_json = "{}"

    memory_context = MEMORY_AWARE_PLANNER_CONTEXT.format(
        recent_turns=turns_text,
        prior_collected_json=prior_collected_json,
    )

    messages = [
        {
            "role": "system",
            "content": (
                "You output only valid JSON. No markdown, no explanation outside the JSON. "
                "Use keys: reasoning (string) and plan (array of step strings)."
            ),
        },
        {
            "role": "user",
            "content": memory_context + "\n\n" + PLAN_PROMPT.format(user_query=user_query),
        },
    ]
    response = llm_client.chat(messages=messages, temperature=0.0)
    content = (response.get("choices") or [{}])[0].get("message", {}).get(
        "content"
    ) or ""
    content = content.strip()

    planner_reasoning: str | None = None
    default_plan = ["list_warehouses", "get_warehouse_summaries", "aggregate"]
    plan = list(default_plan)
    try:
        # Primary format: {"reasoning": "...", "plan": [...]}
        obj_start = content.find("{")
        obj_end = content.rfind("}")
        parsed: Any = None
        if obj_start != -1 and obj_end != -1 and obj_end > obj_start:
            parsed = json.loads(content[obj_start : obj_end + 1])
        else:
            # Backward compatibility: allow raw array output
            arr_start = content.find("[")
            arr_end = content.rfind("]")
            if arr_start != -1 and arr_end != -1 and arr_end > arr_start:
                parsed = json.loads(content[arr_start : arr_end + 1])

        if isinstance(parsed, dict):
            raw_reasoning = parsed.get("reasoning")
            if isinstance(raw_reasoning, str):
                planner_reasoning = raw_reasoning.strip()[:500]
            raw_plan = parsed.get("plan")
            if isinstance(raw_plan, list):
                plan = [s for s in raw_plan if isinstance(s, str) and s in ALLOWED_PLAN_STEPS]
        elif isinstance(parsed, list):
            plan = [s for s in parsed if isinstance(s, str) and s in ALLOWED_PLAN_STEPS]
    except (json.JSONDecodeError, TypeError):
        log_event(logger, event="plan_parse_fallback", details={"raw": content[:300]})

    if "aggregate" not in plan:
        plan.append("aggregate")
    if not plan or plan[0] != "list_warehouses":
        plan = ["list_warehouses"] + [p for p in plan if p != "list_warehouses"]

    log_event(
        logger,
        event="agent_plan",
        details={"plan": plan, "planner_reasoning": planner_reasoning or "(not provided)"},
    )
    return {
        **state,
        "plan": plan,
        "step_index": 0,
        "collected": state.get("collected") or {},
        "planner_reasoning": planner_reasoning,
    }


async def _execute_node(
    state: AgentState,
    *,
    mcp_client: WarehouseMCPClient,
) -> AgentState:
    """Run the current plan step (one or more MCP tool calls) and update collected data."""
    plan = state.get("plan") or []
    step_index = state.get("step_index") or 0
    collected = dict(state.get("collected") or {})
    error = state.get("error")

    if step_index >= len(plan):
        return {**state, "collected": collected, "error": error}

    step = plan[step_index]
    log_event(
        logger, event="execute_step", details={"step": step, "step_index": step_index}
    )

    if step == "aggregate":
        return {
            **state,
            "step_index": step_index + 1,
            "collected": collected,
            "error": error,
        }

    try:
        if step == "list_warehouses":
            result = await _call_tool_with_retries(
                mcp_client=mcp_client,
                tool_name="list_warehouses",
                arguments={},
            )
            data = _parse_tool_result(result)
            if isinstance(data, list):
                collected["warehouses"] = data
            else:
                collected["warehouses"] = [data] if data else []

        elif step == "get_warehouse_summaries":
            warehouses = collected.get("warehouses") or []
            if not warehouses:
                error = (
                    (error or "")
                    + " No warehouses from list_warehouses; skipping get_warehouse_summaries."
                )
            else:
                summaries = {}
                for w in warehouses:
                    wid = w.get("id") if isinstance(w, dict) else w
                    if wid is None:
                        continue
                    res = await _call_tool_with_retries(
                        mcp_client=mcp_client,
                        tool_name="get_warehouse_summary",
                        arguments={"warehouse_id": int(wid)},
                    )
                    try:
                        summaries[str(wid)] = _parse_tool_result(res)
                    except Exception as e:
                        summaries[str(wid)] = {"error": str(e)}
                collected["summaries"] = summaries

        elif step == "get_low_stock_reports":
            warehouses = collected.get("warehouses") or []
            if warehouses:
                low_stock = {}
                for w in warehouses:
                    wid = w.get("id") if isinstance(w, dict) else w
                    if wid is None:
                        continue
                    res = await _call_tool_with_retries(
                        mcp_client=mcp_client,
                        tool_name="get_low_stock_report",
                        arguments={"warehouse_id": int(wid)},
                    )
                    try:
                        low_stock[str(wid)] = _parse_tool_result(res)
                    except Exception as e:
                        low_stock[str(wid)] = {"error": str(e)}
                collected["low_stock"] = low_stock
            else:
                res = await _call_tool_with_retries(
                    mcp_client=mcp_client,
                    tool_name="get_low_stock_report",
                    arguments={},
                )
                try:
                    collected["low_stock"] = _parse_tool_result(res)
                except Exception as e:
                    error = (error or "") + f" get_low_stock_report failed: {e}"

        elif step == "check_inventory":
            warehouses = collected.get("warehouses") or []
            if not warehouses:
                error = (error or "") + " No warehouses; skipping check_inventory."
            else:
                inv = {}
                for w in warehouses:
                    wid = w.get("id") if isinstance(w, dict) else w
                    if wid is None:
                        continue
                    res = await _call_tool_with_retries(
                        mcp_client=mcp_client,
                        tool_name="check_inventory",
                        arguments={"warehouse_id": int(wid)},
                    )
                    try:
                        inv[str(wid)] = _parse_tool_result(res)
                    except Exception as e:
                        inv[str(wid)] = {"error": str(e)}
                collected["inventory"] = inv
    except Exception as e:
        log_event(
            logger, event="execute_step_error", details={"step": step, "error": str(e)}
        )
        error = (error or "") + f" Step '{step}' failed: {e}. "

    return {
        **state,
        "collected": collected,
        "step_index": step_index + 1,
        "error": error or state.get("error"),
    }


def _aggregate_node(state: AgentState, *, llm_client: LLMClient) -> AgentState:
    """Turn collected data and user query into a final answer."""
    user_query = state.get("user_query") or ""
    collected = state.get("collected") or {}
    err = state.get("error") or ""

    try:
        collected_json = json.dumps(collected, indent=2, default=str)
    except Exception:
        collected_json = str(collected)

    prompt = AGGREGATE_PROMPT.format(
        collected_json=collected_json,
        user_query=user_query,
    )
    if err:
        prompt += f"\n\nNote: Some errors occurred during execution: {err}"

    messages = [
        {"role": "user", "content": prompt},
    ]
    response = llm_client.chat(messages=messages, temperature=0.2)
    content = (response.get("choices") or [{}])[0].get("message", {}).get(
        "content"
    ) or ""
    final = content.strip()

    log_event(logger, event="final_answer", details={"answer_preview": final[:200]})
    return {**state, "final_answer": final}


def _route_after_execute(state: AgentState) -> Literal["execute", "aggregate"]:
    """If there are more steps, run execute again; else aggregate."""
    plan = state.get("plan") or []
    step_index = state.get("step_index") or 0
    if step_index < len(plan):
        return "execute"
    return "aggregate"


def create_warehouse_graph(llm_client: LLMClient, mcp_client: WarehouseMCPClient):
    """Build the LangGraph plan -> execute -> aggregate graph.
    Both clients are closed over so nodes work across LangGraph versions.
    """
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph[AgentState, None, AgentState, AgentState](AgentState)

    def plan_fn(s: AgentState, *_args: Any) -> AgentState:
        return _plan_node(s, llm_client=llm_client)

    async def execute_fn(s: AgentState, *_args: Any) -> AgentState:
        return await _execute_node(s, mcp_client=mcp_client)

    def aggregate_fn(s: AgentState, *_args: Any) -> AgentState:
        return _aggregate_node(s, llm_client=llm_client)

    graph.add_node("plan", plan_fn)
    graph.add_node("execute", execute_fn)
    graph.add_node("aggregate", aggregate_fn)

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "execute")
    graph.add_conditional_edges(
        "execute",
        _route_after_execute,
        {"execute": "execute", "aggregate": "aggregate"},
    )
    graph.add_edge("aggregate", END)

    return graph.compile()


async def run_plan_execute_agent(
    user_input: str,
    *,
    llm_client: LLMClient,
    mcp_client: WarehouseMCPClient,
    session_memory: Optional[Dict[str, Any]] = None,
) -> str:
    """Run the graph agent and return the final answer string.

    If ``session_memory`` is provided, this function reads/writes turn context so
    follow-up references across CLI turns can be resolved.
    """
    graph = create_warehouse_graph(llm_client, mcp_client)
    memory = session_memory if session_memory is not None else {}
    recent_turns = memory.get("recent_turns") or []
    if not isinstance(recent_turns, list):
        recent_turns = []
    prior_collected = memory.get("last_collected") or {}
    if not isinstance(prior_collected, dict):
        prior_collected = {}

    initial: AgentState = {
        "user_query": user_input,
        "plan": [],
        "step_index": 0,
        "collected": {},
        "final_answer": None,
        "error": None,
        "recent_turns": recent_turns[-4:],
        "prior_collected": prior_collected,
    }
    result = await graph.ainvoke(initial)
    answer = (
        result.get("final_answer")
        or result.get("error")
        or "I couldn't produce an answer."
    )
    if session_memory is not None:
        updated_turns = list(recent_turns)
        updated_turns.append({"user": user_input, "assistant": answer})
        session_memory["recent_turns"] = updated_turns[-8:]
        session_memory["last_collected"] = result.get("collected") or {}
    return answer
