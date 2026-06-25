# Technology Choices

This document explains **why** each technology is used — and what we deliberately avoided.

## Application profile

- Relational warehouse data: products, inventory, orders, shipments
- ~60 inventory rows, ~20 orders — **operational OLTP scale**, not petabyte analytics
- Multi-agent orchestration over a stable tool API (MCP)
- Interview demo on GCP with justified, minimal cloud footprint

---

## Deployment model: one container, not two

```
┌─────────────────────────────────────────────┐
│           Cloud Run (single container)       │
│                                              │
│  FastAPI (:8080)                             │
│       │                                      │
│       ▼                                      │
│  Orchestrator (LangGraph)                    │
│       │                                      │
│       ├── spawns ──► MCP server (stdio child  │
│       │              process, same container) │
│       │                      │               │
│       │                      ▼               │
│       └── LLM calls ──► Cloud SQL (PostgreSQL)│
│                          via unix socket     │
└─────────────────────────────────────────────┘
```

**We deploy one image to Cloud Run.** The MCP server is **not** a separate container. It runs as a **subprocess** inside the same pod, connected via MCP stdio — identical to local development.

| Approach | Used? | Rationale |
|----------|-------|-----------|
| **1 Cloud Run service** | Yes | Simplest ops for demo; orchestrator + MCP share memory and env |
| **2 containers (app + MCP)** | No | Adds networking, service discovery, and latency for no benefit at this scale |
| **MCP over HTTP on Cloud Run** | No (future) | stdio is fine in-process; HTTP MCP would be a production hardening step |

---

## Data store: Cloud SQL (PostgreSQL), not BigQuery

| | Cloud SQL (PostgreSQL) | BigQuery |
|--|------------------------|----------|
| **Purpose** | Transactional OLTP | Petabyte-scale analytics warehouse |
| **Our data size** | Thousands of rows | Overkill |
| **Our access pattern** | CRUD, joins, FK constraints, orders | Batch scans, aggregations at huge scale |
| **Fits MCP tools?** | Yes — same relational model as SQLite | Poor fit for row-level order updates |

**Decision:** Cloud SQL PostgreSQL is the GCP-native **relational** database. It directly replaces SQLite in production with the same schema and MCP tool surface.

**What we avoided:** BigQuery as the primary store — that would be “using GCP because it’s GCP,” not because the workload is an analytics warehouse.

**Future path:** If analytics volume grows, *replicate* operational data to BigQuery for dashboards — not replace Cloud SQL.

---

## LLM: Vertex AI Gemini

| | Vertex AI | Gemini API key |
|--|-----------|----------------|
| **On GCP** | Native IAM, regional, no key in container | External API key in Secret Manager |
| **Interview story** | “GCP-native inference” | “Prototyping only” |

**Decision:** `LLM_PROVIDER=vertex` on Cloud Run with the runtime service account.

---

## Compute: Cloud Run

| Why Cloud Run | Why not GKE |
|---------------|-------------|
| HTTP API + bursty agent traffic | Cluster ops overhead for a demo |
| Scales to zero (low cost) | Fixed node cost |
| Native Cloud SQL socket mount | Possible but heavier |

**Decision:** Single Cloud Run service hosting FastAPI + orchestrator + in-process MCP.

---

## Infrastructure: Terraform

Defines Cloud SQL, IAM, Artifact Registry, Secret Manager, Cloud Run — reproducible demo environment, not click-ops.

---

## What stays local / in-process

| Component | Local dev | Cloud |
|-----------|-----------|-------|
| Database | SQLite file | Cloud SQL PostgreSQL via `DATABASE_URL` |
| MCP transport | stdio subprocess | stdio subprocess (same container) |
| LLM | mock / API key | Vertex AI |

---

## Honest limitations (good interview material)

1. **MCP stdio in Cloud Run** works but is not how you’d scale multi-tenant MCP in production (→ HTTP/SSE or sidecar pattern).
2. **Single container** couples API and MCP lifecycle (→ split when independent scaling is needed).
3. **Cloud SQL `db-f1-micro`** has cost (~$7–10/month if not on trial) — smallest reasonable GCP relational option.
4. **No read replicas or HA** — fine for demo, not for production SLAs.
