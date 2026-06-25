from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.integrations import LLMClient, WarehouseMCPClient, get_logger, log_event
from app.integrations.gcp.config import is_cloud_sql_configured
from app.core.multi_agent.graph import run_orchestrator


logger = get_logger(__name__)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)


class AskResponse(BaseModel):
    answer: str
    intent: str | None = None
    workflow: str | None = None
    error: str | None = None
    data_source: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.llm_client = LLMClient()
    app.state.mcp_client = WarehouseMCPClient()
    await app.state.mcp_client.connect()
    log_event(
        logger,
        event="api_started",
        details={
            "cloud_sql_configured": is_cloud_sql_configured(),
            "llm_provider": app.state.llm_client._provider,  # noqa: SLF001
        },
    )
    try:
        yield
    finally:
        await app.state.mcp_client.aclose()


app = FastAPI(
    title="Warehouse Orchestrator API",
    description="Multi-agent warehouse management on Cloud Run",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "cloud_sql_configured": is_cloud_sql_configured(),
    }


@app.post("/ask", response_model=AskResponse)
async def ask(body: AskRequest) -> AskResponse:
    llm_client: LLMClient = app.state.llm_client
    mcp_client: WarehouseMCPClient = app.state.mcp_client

    log_event(logger, event="api_ask", details={"question_preview": body.question[:200]})
    try:
        state = await run_orchestrator(
            body.question,
            llm_client=llm_client,
            mcp_client=mcp_client,
        )
    except Exception as exc:
        log_event(logger, event="api_error", details={"error": str(exc)})
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    reporting = (state.get("shared_context") or {}).get("reporting") or {}
    data_source = reporting.get("data_source")
    if not data_source and is_cloud_sql_configured():
        data_source = "postgresql"

    return AskResponse(
        answer=state.get("final_answer") or state.get("error") or "",
        intent=state.get("intent"),
        workflow=state.get("workflow"),
        error=state.get("error"),
        data_source=data_source,
    )
