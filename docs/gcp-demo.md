# GCP Demo Guide

Minimal Google Cloud deployment: **Cloud SQL (PostgreSQL) + Vertex AI + Cloud Run + Terraform**.

See also: [technology-choices.md](technology-choices.md) for **why** each service was chosen.

## Architecture

```mermaid
graph TB
    User[User / curl] --> CRService[Cloud Run service]
    subgraph Container[Cloud Run container]
        API[FastAPI]
        Orch[Orchestrator]
        MCP[MCP server<br/>stdio subprocess]
        API --> Orch --> MCP
    end
    CRService --> Container
    Orch --> VAI[Vertex AI Gemini]
    MCP --> SQL[(Cloud SQL PostgreSQL)]
    TF[Terraform] -.-> SQL
    TF -.-> CRService
```

**Important:** MCP is **not** a second container. It runs inside the Cloud Run container as a child process.

## Prerequisites

- Google Cloud account ([free trial](https://cloud.google.com/free))
- `gcloud`, Terraform >= 1.5, Docker
- Billing budget alert recommended ($10)

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
```

## Step 1 — Terraform (infra)

```bash
cd deployment/terraform
cp terraform.tfvars.example terraform.tfvars   # set project_id
terraform init
terraform plan    # preview what will be created
terraform apply   # create infra (type yes when prompted)
```

Creates:
- Cloud SQL PostgreSQL (`db-f1-micro`)
- Secret Manager secret with `DATABASE_URL`
- Artifact Registry repository
- Cloud Run service (needs image — step 3)
- IAM: `cloudsql.client`, `aiplatform.user`

## Step 2 — Seed Cloud SQL

Cloud SQL uses a public IP for this demo (required connectivity). Seed from your laptop via **Cloud SQL Auth Proxy**:

```bash
# Terminal 1 — proxy (use connection name from terraform output)
cloud-sql-proxy YOUR_PROJECT:europe-west2:warehouse-db-demo

# Terminal 2 — seed (fetch DATABASE_URL from Secret Manager or construct manually)
gcloud secrets versions access latest --secret=warehouse-database-url > /tmp/dburl.txt
# On Windows PowerShell, copy the secret value and set:
$env:DATABASE_URL = "postgresql://warehouse_app:...@/warehouse?host=127.0.0.1:5432"
# When using proxy, override host to TCP:
$env:DATABASE_URL = "postgresql://warehouse_app:PASSWORD@127.0.0.1:5432/warehouse"

pip install -e ".[gcp]"
python scripts/seed_postgres.py
```

Verify tables in [Cloud SQL console](https://console.cloud.google.com/sql).

## Step 3 — Build and push image

Cloud Run requires **one container image** in Artifact Registry:

```powershell
.\scripts\push_image.ps1 -ProjectId YOUR_PROJECT_ID -Region europe-west2 -Tag demo1
```

```bash
# Linux/macOS
./scripts/push_image.sh YOUR_PROJECT_ID europe-west2 demo1
```
if you don't have docker, you canuse GCP to build your image.
from the project root:

```bash
@"
steps:
  - name: 'gcr.io/cloud-builders/docker'
    args:
      - build
      - '-f'
      - deployment/docker/Dockerfile.cloudrun
      - '-t'
      - europe-west2-docker.pkg.dev/agentic-warehouse-management/warehouse/orchestrator:demo1
      - '.'
images:
  - europe-west2-docker.pkg.dev/agentic-warehouse-management/warehouse/orchestrator:demo1
"@ | Set-Content -Path cloudbuild.yaml -Encoding UTF8

gcloud builds submit . --config cloudbuild.yaml
```
That uploads your code, builds the image on GCP, and pushes it to Artifact Registry

## Step 4 — Deploy Cloud Run

```bash
cd deployment/terraform
terraform apply -var="image_tag=demo1"
```

```bash
curl -s "$(terraform output -raw cloud_run_url)/health"
curl -s -X POST "$(terraform output -raw cloud_run_url)/ask" \
  -H "Content-Type: application/json" \
  -d '{"question":"Generate an operations report with warehouse utilization and low-stock alerts"}'
```

## Local API against Cloud SQL

```bash
# With Cloud SQL Auth Proxy running:
export DATABASE_URL=postgresql://warehouse_app:PASSWORD@127.0.0.1:5432/warehouse
export LLM_PROVIDER=mock
warehouse-api
```

## Environment variables (Cloud Run)

| Variable | Source | Purpose |
|----------|--------|---------|
| `DATABASE_URL` | Secret Manager | Cloud SQL PostgreSQL connection |
| `LLM_PROVIDER` | Terraform | `vertex` |
| `GCP_PROJECT` / `GCP_REGION` | Terraform | Vertex AI |
| `CLOUD_SQL_CONNECTION_NAME` | Terraform | Unix socket mount path |

## Cost notes

| Service | Demo cost |
|---------|-----------|
| Cloud SQL `db-f1-micro` | ~$7–10/month (may be covered by free trial) |
| Cloud Run | ~$0 on free tier |
| Vertex AI | Cents per demo on trial |
| Artifact Registry | Negligible |

## Cleanup

```bash
cd deployment/terraform && terraform destroy
```

## Interview script (2 min)

1. **Problem:** Warehouse ops need natural-language access to inventory and orders.
2. **Architecture:** Multi-agent orchestrator + MCP tool layer + **Cloud SQL** (relational, right-sized).
3. **GCP:** One Cloud Run container; Vertex for LLM; Terraform for infra.
4. **Not BigQuery:** OLTP workload, not petabyte analytics — Cloud SQL is the correct GCP relational store.
5. **Not two containers:** MCP runs in-process via stdio; would split only when scaling demands it.

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Cloud Run 500 on /ask | Check Cloud SQL seeded; read Cloud Run logs |
| MCP subprocess error | Image must include `pip install -e ".[gcp]"` |
| Cannot seed DB | Start Cloud SQL Auth Proxy; check `DATABASE_URL` |
| Vertex 403 | Enable `aiplatform.googleapis.com`; check service account IAM |
