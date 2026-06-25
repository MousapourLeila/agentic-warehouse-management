# Architecture

This document describes the system design for the agentic warehouse management platform.

## System Overview

The platform follows a layered architecture:

```
User ↔ CLI / FastAPI ↔ Agent Layer ↔ MCP Client ↔ MCP Server ↔ SQLite | PostgreSQL
                              ↓
                         LLM Provider
```

| Layer | Responsibility |
|-------|----------------|
| **MCP Server** | Thin tool adapter; delegates validation and business rules to `app/schemas` + `app/services` |
| **Agents** | Reasoning, planning, orchestration, natural-language responses |
| **LLM Provider** | Classification, planning, and aggregation (abstracted behind `LLMClient`) |
| **Evaluation** | Offline quality measurement with deterministic metrics + LLM-as-judge |

Entry points: `warehouse-agent` (single-agent CLI), `warehouse-orchestrator` (multi-agent CLI), `warehouse-api` (FastAPI on Cloud Run / local), `warehouse-eval` (batch harness).

Transport between agents and the data layer uses MCP over **stdio** — agents spawn the MCP server as a subprocess with no network configuration.

## Data Layer (MCP Server)

### Storage

**Local:** SQLite via `WAREHOUSE_DB_PATH` (default `data/warehouse.db`).

**GCP / production:** PostgreSQL when `DATABASE_URL` is set (`app.persistence.db` auto-selects the backend). Cloud Run mounts Cloud SQL via unix socket; the MCP tool surface is unchanged.

### Schema

| Entity | Purpose |
|--------|---------|
| `warehouse` | Physical locations with capacity |
| `product` | SKU catalog with categories and reorder thresholds |
| `inventory_item` | Per-warehouse stock levels |
| `order` | Customer/internal orders with lifecycle status |
| `shipment` | Fulfillment records linked to orders and warehouses |

### Tools

Ten MCP tools expose warehouse operations:

- `search_products`, `get_product_details`, `check_inventory`
- `create_order`, `update_order_status`, `record_shipment`
- `transfer_stock`, `get_warehouse_summary`, `list_warehouses`, `get_low_stock_report`

### Error Contract

All tools return a structured envelope:

```json
{ "ok": true, "data": { ... } }
{ "ok": false, "error": { "type": "...", "message": "...", "details": { ... } } }
```

Error types include `invalid_input`, `not_found`, and `business_rule_violation`.

### Domain Rules

- Creating an order does **not** decrement inventory — stock changes require explicit `transfer_stock` or shipment flows.
- Warehouse capacity is informational; the database does not hard-block over-capacity operations.
- Orders and shipments use enum-constrained status fields.

## Single Agent

The single-agent assistant (`app.core.single_agent`) implements a **plan → execute → aggregate** LangGraph:

1. **Plan** — LLM produces a multi-step plan from a fixed vocabulary (`list_warehouses`, `get_warehouse_summaries`, etc.)
2. **Execute** — Each step invokes MCP tools with retries and structured logging
3. **Aggregate** — LLM synthesizes collected data into a natural-language answer

Session memory preserves recent turns and prior collected data for follow-up questions within a CLI session.

## Multi-Agent Orchestrator

The orchestrator (`app.core.multi_agent`) routes complex requests through specialized agents:

| Agent | Role | Tools invoked in code |
|-------|------|----------------------|
| **Triage** | Intent and workflow classification (LLM-only) | — |
| **Inventory** | Low-stock analysis, rebalance *planning* (placeholder), warehouse overview | `get_low_stock_report`; fallback: `list_warehouses`, `get_warehouse_summary` |
| **Fulfillment** | Restock orders, pending-order processing | `create_order`; `process_pending_orders`: `list_warehouses`, `update_order_status`, `record_shipment` |
| **Reporting** | Operations / utilization reports | `list_warehouses`, `get_warehouse_summary` |

`transfer_stock` exists on the MCP server but is **not** called by any orchestrator agent today. Rebalance workflows produce a placeholder plan and rely on the aggregate LLM to explain next steps.

`process_pending_orders` only executes `update_order_status` / `record_shipment` when numeric order IDs appear in the user request (there is no `list_orders` MCP tool). `simple_fulfillment` workflows are intentionally no-ops in the fulfillment agent; the aggregate step carries the response.

### Shared State

`OrchestratorState` carries:

- `user_request`, `intent`, `workflow`
- `shared_context` — structured JSON shared across agents
- `messages` — inter-agent envelopes with sender, intent, confidence, payload
- `trace` — structured execution events
- `error`, `final_answer`, `max_hops`, `hops`

### Routing

Workflow-driven conditional edges prevent circular routing:

```
START → triage → (specialist agent[s]) → aggregate → END
```

| Workflow | Route |
|----------|-------|
| `restock_low_stock` | triage → inventory → fulfillment → aggregate |
| `process_pending_orders` | triage → fulfillment → aggregate |
| `operations_report` | triage → reporting → aggregate |
| `rebalance_inventory` | triage → inventory → reporting → aggregate |
| Intent fallback (`simple_*` / unknown) | triage → inventory \| fulfillment \| reporting → aggregate |

### Safety

- `max_hops` guard prevents unbounded graph traversal
- Per-tool `asyncio.wait_for` timeouts
- Errors accumulate non-fatally and surface in the final answer

## LLM Abstraction

`LLMClient` in `app.integrations` provides a unified `chat()` interface across:

| Provider | Use Case |
|----------|----------|
| `gemini` | Default; Google AI Studio API key (`GEMINI_API_KEY`) |
| `vertex` | Vertex AI Gemini on GCP (ADC / service account; used on Cloud Run) |
| `openai` | OpenAI chat completions |
| `local` | HTTP endpoint (Ollama proxy in `services/local_llm/`) |
| `mock` | Deterministic offline responses for CI and demos |

Agents use JSON-in-prompt control rather than native tool-calling APIs, keeping the stack provider-agnostic.

## Evaluation Framework

The evaluation harness runs batch scenarios against the orchestrator and scores:

- **Tool call accuracy** — Expected vs actual tool invocations
- **Task completion** — Whether the stated goal was achieved
- **Efficiency** — Tool calls vs optimal plan
- **Error recovery** — Graceful handling of invalid operations
- **LLM-as-judge** — Relevance, correctness, completeness, safety (1–5)

Scenarios are defined in YAML under `evaluation/scenarios/`. See [evaluation.md](evaluation.md) for details.

## Observability

- JSON-structured logs via `app.integrations.logging`
- Per-request orchestrator traces from `warehouse-orchestrator` CLI (default `examples/orchestrator/trace-<id>.jsonl`, override with `WAREHOUSE_TRACES_DIR`)
- Evaluation reports in `evaluation/results/`

## Diagrams

| Diagram | Path |
|---------|------|
| System overview | [diagrams/system-overview.mmd](diagrams/system-overview.mmd) |
| MCP server | [diagrams/mcp-server.mmd](diagrams/mcp-server.mmd) |
| Single agent | [diagrams/single-agent.mmd](diagrams/single-agent.mmd) |
| Multi-agent sequence | [diagrams/multi-agent.mmd](diagrams/multi-agent.mmd) |
| GCP deployment | [diagrams/gcp-deployment.mmd](diagrams/gcp-deployment.mmd) |

Render Mermaid diagrams in GitHub, VS Code, or [mermaid.live](https://mermaid.live).

## Google Cloud Deployment

See **[docs/gcp-demo.md](gcp-demo.md)** and **[docs/technology-choices.md](technology-choices.md)**.

### Data model on GCP

| Layer | Technology | Used by |
|-------|------------|---------|
| Operational DB | Cloud SQL PostgreSQL | All MCP tools (same schema as local SQLite) |
| Deployment | **One** Cloud Run container | FastAPI + orchestrator + MCP subprocess |

### Target GCP diagram

See [diagrams/gcp-deployment.mmd](diagrams/gcp-deployment.mmd) (also inlined in [gcp-demo.md](gcp-demo.md)).

## Deployment Considerations

For production deployments beyond this reference implementation:

- Add PostgreSQL connection pooling (Cloud SQL is already supported via `DATABASE_URL`)
- Front MCP with authenticated HTTP/SSE transport or an API gateway
- Externalize traces to Langfuse, Datadog, or CloudWatch
- Add rate limiting and cost controls on LLM calls
- Run agents as stateless workers with durable session storage
