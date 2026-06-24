# Agentic Warehouse Management Platform

An MCP-based agentic system for inventory, fulfillment, and warehouse operations. The platform combines a typed data layer (MCP server + SQLite), a single-agent assistant, a multi-agent orchestrator, and an evaluation harness for quality assurance.

## Features

- **MCP data layer** — 10 warehouse tools with structured error envelopes and Pydantic validation
- **Single agent** — LangGraph plan → execute → aggregate loop with session memory
- **Multi-agent orchestrator** — Triage, inventory, fulfillment, and reporting specialists coordinated via LangGraph
- **LLM abstraction** — Switch between Gemini, OpenAI, local models, or mock mode via environment variables
- **Evaluation harness** — 12 YAML scenarios with automated metrics and LLM-as-judge scoring
- **Structured logging** — JSON logs for tool calls, LLM requests, and orchestration traces

## Architecture

```
User → Agent(s) / Orchestrator → MCP Client → MCP Server → SQLite
                      ↓
                 LLM Provider
```

See [docs/architecture.md](docs/architecture.md) for detailed design and [docs/diagrams/](docs/diagrams/) for Mermaid diagrams.

## Quick Start

### Prerequisites

- Python 3.11+
- (Optional) API key for Gemini or OpenAI when not using mock mode

### Installation

```bash
git clone https://github.com/<your-org>/agentic-wearhouse-management.git
cd agentic-wearhouse-management

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -e ".[dev]"
cp .env.example .env
```

### Seed the database

```bash
warehouse-seed
# or: python scripts/seed_database.py
```

This creates `data/warehouse.db` with sample warehouses, products, inventory, orders, and shipments.

### Run the MCP server (standalone)

```bash
warehouse-mcp
# or: python -m warehouse.mcp_server
```

The server uses stdio transport and is typically spawned automatically by agents.

### Run the single agent

```bash
# Offline demo (no API key required)
set LLM_PROVIDER=mock
warehouse-agent
```

Example prompts:
- *Which products are running low on stock across all warehouses?*
- *Give me a utilization report for all warehouses.*

### Run the multi-agent orchestrator

```bash
set LLM_PROVIDER=mock
warehouse-orchestrator
```

Example prompts:
- *Check low stock and create restocking orders.*
- *Generate a full operations report.*
- *Rebalance inventory across warehouses.*

Traces are written to `examples/orchestrator/trace-<id>.jsonl`.

### Run evaluation

```bash
set LLM_PROVIDER=mock
warehouse-eval
```

Reports are saved under `src/warehouse/evaluation/results/`.

### Run tests

```bash
pytest
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `gemini` | `gemini`, `openai`, `local`, or `mock` |
| `GEMINI_API_KEY` | — | Required for Gemini |
| `OPENAI_API_KEY` | — | Required for OpenAI |
| `LLM_MODEL` | provider default | Override model name |
| `LOCAL_LLM_ENDPOINT` | `http://127.0.0.1:8001/v1/chat/completions` | Local LLM proxy URL |
| `WAREHOUSE_DB_PATH` | `data/warehouse.db` | SQLite database path |
| `WAREHOUSE_DATA_DIR` | `data/` | Data directory |
| `WAREHOUSE_TRACES_DIR` | `examples/orchestrator/` | Trace output directory |
| `MCP_SERVER_COMMAND` | `python -m warehouse.mcp_server` | Override MCP spawn command |

Copy `.env.example` for a full list.

## Project Structure

```
agentic-wearhouse-management/
├── src/warehouse/
│   ├── common/           # LLM client, logging, MCP client
│   ├── mcp_server/       # MCP tools, services, SQLite access
│   ├── agent/            # Single-agent LangGraph assistant
│   ├── orchestrator/     # Multi-agent orchestration
│   └── evaluation/       # Harness, metrics, test scenarios
├── scripts/              # Database seeding
├── services/local_llm/   # Optional Ollama-backed LLM proxy
├── docs/                 # Architecture and diagrams
├── examples/             # Sample agent transcripts and traces
└── tests/                # Unit tests
```

## Docker

```bash
docker compose up --build
```

Runs the orchestrator with mock LLM by default. Override `LLM_PROVIDER` and API keys in `docker-compose.yml`.

## Local LLM (optional)

For fully local inference via Ollama:

```bash
pip install -e ".[local-llm]"
cd services/local_llm && python server.py
```

Set `LLM_PROVIDER=local` and run any agent CLI.

## License

MIT
