from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

from warehouse.common import LLMClient, WarehouseMCPClient, get_logger, log_event
from warehouse.config import get_traces_dir
from warehouse.orchestrator.graph import run_orchestrator


logger = get_logger(__name__)


def _write_trace(state: Dict[str, Any]) -> None:
    traces_dir = get_traces_dir()
    traces_dir.mkdir(parents=True, exist_ok=True)
    trace_id = str(state.get("trace_id") or "unknown")
    safe_trace_id = "".join(ch for ch in trace_id if ch.isalnum() or ch in {"-", "_"})
    path = traces_dir / f"trace-{safe_trace_id}.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(state, default=str))
        f.write("\n")


async def _run() -> None:
    llm_client = LLMClient()

    async with WarehouseMCPClient() as mcp_client:
        tools = await mcp_client.list_tools()
        log_event(
            logger,
            event="orchestrator_started",
            details={"tool_count": len(tools)},
        )

        print("Warehouse Orchestrator — Multi-Agent System")
        print("Type 'exit' to quit.")

        while True:
            try:
                user_input = input("> ").strip()
            except EOFError:
                break

            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                break

            log_event(
                logger,
                event="user_input",
                details={"text": user_input[:200]},
            )
            try:
                state = await run_orchestrator(
                    user_input,
                    llm_client=llm_client,
                    mcp_client=mcp_client,
                )
            except Exception as exc:
                log_event(
                    logger,
                    event="orchestrator_error",
                    details={"error": str(exc)},
                    msg="Orchestrator error while handling request.",
                )
                print(f"[error] {exc}")
                continue

            _write_trace(state)

            answer = state.get("final_answer") or state.get("error") or ""
            print(answer)


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
