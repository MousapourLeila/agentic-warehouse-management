from __future__ import annotations

import os
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.config import get_mcp_server_command, mcp_subprocess_env
from app.integrations.logging import get_logger, log_event


logger = get_logger(__name__)


@dataclass
class MCPToolDescription:
    name: str
    description: str | None
    input_schema: Mapping[str, Any]


class WarehouseMCPClient:
    """Async MCP stdio client for the warehouse data layer."""

    def __init__(self) -> None:
        self._exit_stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> "WarehouseMCPClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:  # type: ignore[override]
        await self.aclose()

    async def connect(self) -> None:
        if self._session is not None:
            return

        command, args = get_mcp_server_command()
        env = mcp_subprocess_env()
        log_event(
            logger,
            event="mcp_connect",
            details={"command": command, "args": args},
        )

        self._exit_stack = AsyncExitStack()
        stdio_transport = await self._exit_stack.enter_async_context(
            stdio_client(
                StdioServerParameters(
                    command=command,
                    args=args,
                    env=env,
                )
            )
        )
        read, write = stdio_transport
        self._session = await self._exit_stack.enter_async_context(
            ClientSession(read, write)
        )
        await self._session.initialize()

    async def aclose(self) -> None:
        if self._exit_stack is not None:
            await self._exit_stack.aclose()
        self._exit_stack = None
        self._session = None

    async def list_tools(self) -> List[MCPToolDescription]:
        if self._session is None:
            raise RuntimeError("MCP client is not connected.")

        tools_result = await self._session.list_tools()
        tools: List[MCPToolDescription] = []
        for tool in tools_result.tools:
            tools.append(
                MCPToolDescription(
                    name=tool.name,
                    description=tool.description,
                    input_schema=tool.inputSchema or {},
                )
            )
        return tools

    async def call_tool(
        self,
        name: str,
        arguments: Mapping[str, Any],
        *,
        agent_id: str | None = None,
    ) -> Dict[str, Any]:
        if self._session is None:
            raise RuntimeError("MCP client is not connected.")

        log_event(
            logger,
            event="tool_call",
            agent_id=agent_id,
            details={"tool_name": name, "arguments": dict(arguments)},
        )

        result = await self._session.call_tool(name, arguments)

        items: List[Dict[str, Any]] = []
        for content in result.content:
            if hasattr(content, "model_dump"):
                items.append(content.model_dump())  # type: ignore[call-arg]
            elif hasattr(content, "dict"):
                items.append(content.dict())  # type: ignore[call-arg]
            else:
                items.append({"type": type(content).__name__, "value": str(content)})

        first_preview = None
        if items:
            first = items[0]
            if isinstance(first, dict) and first.get("type") == "text":
                text = first.get("text", "")
                if isinstance(text, str):
                    first_preview = text[:300]

        log_event(
            logger,
            event="tool_result",
            agent_id=agent_id,
            details={
                "tool_name": name,
                "item_count": len(items),
                "first_text_preview": first_preview,
            },
        )

        return {"content": items}
