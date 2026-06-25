from __future__ import annotations

import asyncio

from app.core.single_agent.graph import run_plan_execute_agent
from app.integrations import LLMClient, WarehouseMCPClient, get_logger, log_event


logger = get_logger(__name__)


async def _run() -> None:
    llm_client = LLMClient()
    session_memory: dict[str, object] = {}

    async with WarehouseMCPClient() as mcp_client:
        tools = await mcp_client.list_tools()
        log_event(
            logger,
            event="agent_started",
            details={"tool_count": len(tools), "mode": "plan_execute"},
        )

        print("Warehouse Agent — Plan → Execute → Aggregate")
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

            log_event(logger, event="user_input", details={"text": user_input[:200]})
            try:
                answer = await run_plan_execute_agent(
                    user_input,
                    llm_client=llm_client,
                    mcp_client=mcp_client,
                    session_memory=session_memory,
                )
            except Exception as exc:
                log_event(
                    logger,
                    event="agent_error",
                    details={"error": str(exc)},
                    msg="Agent error while handling request.",
                )
                print(f"[error] {exc}")
                continue

            print(answer)


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
