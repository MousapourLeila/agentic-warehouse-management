# Architecture

This document describes the system design for the agentic warehouse management platform.

## System Overview

The platform follows a layered architecture:

```
User ↔ Agent Layer ↔ MCP Client ↔ MCP Server ↔ SQLite
              ↓
         LLM Provider
```

| Layer | Responsibility |
|-------|----------------|
| **MCP Server** | Persistence, validation, business rules, tool surface |
| **Agents** | Reasoning, planning, orchestration, natural-language responses |
| **LLM Provider** | Classification, planning, and aggregation (abstracted behind `LLMClient`) |
| **Evaluation** | Offline quality measurement with deterministic metrics + LLM-as-judge |

Transport between agents and the data layer uses MCP over **stdio** — agents spawn the MCP server as a subprocess with no network configuration.

## Data Layer (MCP Server)

### Storage

SQLite provides zero-admin, transactional storage suitable for single-node deployments. The database path is configurable via `WAREHOUSE_DB_PATH`.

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

The single-agent assistant (`warehouse.agent`) implements a **plan → execute → aggregate** LangGraph:

1. **Plan** — LLM produces a multi-step plan from a fixed vocabulary (`list_warehouses`, `get_warehouse_summaries`, etc.)
2. **Execute** — Each step invokes MCP tools with retries and structured logging
3. **Aggregate** — LLM synthesizes collected data into a natural-language answer

Session memory preserves recent turns and prior collected data for follow-up questions within a CLI session.

## Multi-Agent Orchestrator

The orchestrator (`warehouse.orchestrator`) routes complex requests through specialized agents:

| Agent | Role | Primary Tools |
|-------|------|---------------|
| **Triage** | Intent and workflow classification (LLM-only) | — |
| **Inventory** | Stock monitoring, transfers, rebalance planning | `get_low_stock_report`, `transfer_stock`, `check_inventory` |
| **Fulfillment** | Orders and shipments | `create_order`, `record_shipment`, `update_order_status` |
| **Reporting** | Analytics and utilization | `get_warehouse_summary`, `list_warehouses` |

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
START → triage → inventory | fulfillment | reporting → aggregate → END
```

Multi-step workflows (e.g., `restock_low_stock`) chain agents: inventory → fulfillment → aggregate.

### Safety

- `max_hops` guard prevents unbounded graph traversal
- Per-tool `asyncio.wait_for` timeouts
- Errors accumulate non-fatally and surface in the final answer

## LLM Abstraction

`LLMClient` in `warehouse.common` provides a unified `chat()` interface across:

| Provider | Use Case |
|----------|----------|
| `gemini` | Default; Google Generative AI with rate-limit retry |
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

Scenarios are defined in YAML under `src/warehouse/evaluation/test_scenarios/`. See [evaluation.md](evaluation.md) for details.

## Observability

- JSON-structured logs via `warehouse.common.logging`
- Per-request orchestrator traces in `examples/orchestrator/`
- Evaluation reports in `src/warehouse/evaluation/results/`

## Diagrams

| Diagram | Path |
|---------|------|
| System overview | [diagrams/system-overview.mmd](diagrams/system-overview.mmd) |
| MCP server | [diagrams/mcp-server.mmd](diagrams/mcp-server.mmd) |
| Single agent | [diagrams/single-agent.mmd](diagrams/single-agent.mmd) |
| Multi-agent sequence | [diagrams/multi-agent.mmd](diagrams/multi-agent.mmd) |

Render Mermaid diagrams in GitHub, VS Code, or [mermaid.live](https://mermaid.live).

## Deployment Considerations

For production deployments beyond this reference implementation:

- Replace SQLite with PostgreSQL and add connection pooling
- Front MCP with authenticated HTTP/SSE transport or an API gateway
- Externalize traces to Langfuse, Datadog, or CloudWatch
- Add rate limiting and cost controls on LLM calls
- Run agents as stateless workers with durable session storage
