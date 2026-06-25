# Agentic Warehouse Management Application

An MCP-based agentic system for inventory, fulfillment, and warehouse operations. The system combines a typed data layer (MCP server + SQLite/PostgreSQL), a multi-agent intelligence layer, GCP deployment (Cloud SQL + Vertex AI + Cloud Run), and a local evaluation harness.

## Features

- **Data layer: DB + MCP server** — 10 warehouse tools with structured error envelopes and Pydantic validation
- **Multi-agent intelligence layer** — Triage, inventory, fulfillment, and reporting specialists coordinated via LangGraph-based orchestrator
- **GCP deployment** — Cloud SQL PostgreSQL, Vertex AI Gemini, Cloud Run (single container), Terraform
- **LLM client abstraction** — Gemini, **Vertex AI**, OpenAI, local models, or mock via environment variables
- **Evaluation harness** — 12 YAML scenarios with automated metrics and LLM-as-judge scoring
- **Structured logging** — JSON logs for tool calls, LLM requests, and orchestration traces

## Architecture

```
User → CLI / FastAPI → Agent(s) / Orchestrator → MCP Client → MCP Server → SQLite | PostgreSQL
                              ↓
                         LLM Provider
```

See [docs/architecture.md](docs/architecture.md) for detailed design, [docs/gcp-demo.md](docs/gcp-demo.md) for **Google Cloud deployment**, and [docs/diagrams/](docs/diagrams/) for Mermaid diagrams.

## Google Cloud 

Deploy the minimal GCP slice: **Cloud SQL + Vertex AI + Cloud Run + Terraform**.

See [docs/technology-choices.md](docs/technology-choices.md) for why each service was chosen.

```bash
pip install -e ".[gcp]"
cd deployment/terraform; Copy-Item terraform.tfvars.example terraform.tfvars  # set project_id
terraform init; terraform apply

# Seed Cloud SQL via Auth Proxy — see docs/gcp-demo.md
python scripts/seed_postgres.py

.\scripts\push_image.ps1 -ProjectId YOUR_PROJECT_ID   # builds & pushes Docker image
terraform apply -var="image_tag=demo1"
```

Full walkthrough: **[docs/gcp-demo.md](docs/gcp-demo.md)**

## Quick Start (local)

### Prerequisites

- Python 3.11+
- (Optional) API key for Gemini or OpenAI when not using mock mode

### Installation

```bash
cd agentic-warehouse-management

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate
# Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#.\.venv\Scripts\Activate.ps1

pip install -e ".[dev,gcp]"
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
# or: python -m mcp_server
```

The server uses stdio transport and is typically spawned automatically by agents.

### Run the single-agent CLI

```bash
set LLM_PROVIDER=mock
warehouse-agent
```

### Run the multi-agent HTTP API (local or Cloud Run)

Set `.env` variables or use mock:

```bash
set LLM_PROVIDER=mock
warehouse-api
# POST http://127.0.0.1:8080/ask  {"question": "..."}
```

### Run the multi-agent orchestrator CLI

```bash
set LLM_PROVIDER=mock
warehouse-orchestrator
```

Example prompts:
- *Check low stock and create restocking orders.*
- *Generate a full operations report.*
- *Rebalance inventory across warehouses.*

Traces are written to `examples/multi-agent-traces/trace-<id>.jsonl`.

### Run evaluation

```bash
set LLM_PROVIDER=mock
warehouse-eval
```

Reports are saved under `evaluation/results/`.

### Run tests

```bash
pytest
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `gemini` | `gemini`, `vertex`, `openai`, `local`, or `mock` |
| `GCP_PROJECT` | — | GCP project (Vertex AI) |
| `GCP_REGION` | `europe-west2` | Vertex AI / Cloud SQL region |
| `DATABASE_URL` | — | PostgreSQL connection (Cloud SQL on GCP) |
| `VERTEX_MODEL` | `gemini-2.0-flash-001` | Vertex AI model |
| `GEMINI_API_KEY` | — | Required for Gemini |
| `OPENAI_API_KEY` | — | Required for OpenAI |
| `LLM_MODEL` | provider default | Override model name |
| `LOCAL_LLM_ENDPOINT` | `http://127.0.0.1:8001/v1/chat/completions` | Local LLM proxy URL |
| `WAREHOUSE_DB_PATH` | `data/warehouse.db` | SQLite database path |
| `WAREHOUSE_DATA_DIR` | `data/` | Data directory |
| `WAREHOUSE_TRACES_DIR` | `examples/multi-agent-traces/` | Orchestrator CLI trace output directory |
| `MCP_SERVER_COMMAND` | `python -m mcp_server` | Override MCP spawn command |

Copy `.env.example` for a full list.

## Project Structure

```
agentic-warehouse-management/
├── docs/
├── evaluation/           # Harness, metrics, judge, scenarios
├── scripts/              # Seed SQLite/Postgres, push image
├── tests/
├── deployment/
│   ├── terraform/        # Cloud SQL, IAM, Artifact Registry, Cloud Run
│   └── docker/           # Dockerfile, docker-compose
└── src/
    ├── mcp_server/       # MCP tool surface (thin adapter)
    └── app/
        ├── config/
        ├── models/
        ├── schemas/
        ├── services/     # Business logic
        ├── persistence/  # DB connections
        ├── api/          # FastAPI for Cloud Run
        ├── core/
        │   ├── single_agent/
        │   └── multi_agent/
        └── integrations/ # LLM, logging, MCP client, GCP helpers
```

## Docker

**Cloud Run image** (same Dockerfile used by `scripts/push_image.ps1`):

```bash
docker build -f deployment/docker/Dockerfile.cloudrun -t warehouse-orchestrator .
```

A copy also exists at `Dockerfile.cloudrun` in the repo root.

**Local compose (CLI):**

Runs the orchestrator with mock LLM by default. Override `LLM_PROVIDER` and API keys in `docker-compose.yml`.

## Local LLM (optional)

For fully local inference via Ollama:

```bash
pip install -e ".[local-llm]"
cd services/local_llm && python server.py
```

Set `LLM_PROVIDER=local` and run any agent CLI.

