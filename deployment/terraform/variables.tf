variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region for Cloud Run, Cloud SQL, and Vertex AI"
  type        = string
  default     = "europe-west2"
}

variable "environment" {
  description = "Environment suffix for resource names"
  type        = string
  default     = "demo"
}

variable "image_tag" {
  description = "Container image tag (build and push before apply)"
  type        = string
  default     = "demo1"
}

variable "service_name" {
  description = "Cloud Run service name"
  type        = string
  default     = "warehouse-orchestrator"
}

variable "llm_provider" {
  description = "LLM_PROVIDER env var for the orchestrator (vertex recommended on GCP)"
  type        = string
  default     = "vertex"
}

variable "vertex_model" {
  description = "Vertex AI Gemini model name"
  type        = string
  default     = "gemini-2.0-flash-001"
}

variable "allow_unauthenticated" {
  description = "Allow public HTTP access to Cloud Run (demo only)"
  type        = bool
  default     = true
}

variable "cloud_sql_tier" {
  description = "Cloud SQL machine tier (db-f1-micro is the smallest shared-core option)"
  type        = string
  default     = "db-f1-micro"
}

variable "database_name" {
  description = "PostgreSQL database name"
  type        = string
  default     = "warehouse"
}

variable "database_user" {
  description = "PostgreSQL application user"
  type        = string
  default     = "warehouse_app"
}

locals {
  image_url = "${var.region}-docker.pkg.dev/${var.project_id}/warehouse/orchestrator:${var.image_tag}"
}
