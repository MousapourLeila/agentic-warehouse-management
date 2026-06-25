output "cloud_run_url" {
  description = "HTTPS URL for the orchestrator API"
  value       = google_cloud_run_v2_service.orchestrator.uri
}

output "artifact_registry_repository" {
  description = "Artifact Registry repository for docker push"
  value       = google_artifact_registry_repository.warehouse.name
}

output "docker_image_url" {
  description = "Full image URL used by Cloud Run"
  value       = local.image_url
}

output "cloud_sql_connection_name" {
  description = "Cloud SQL instance connection name"
  value       = google_sql_database_instance.warehouse.connection_name
}

output "database_name" {
  description = "PostgreSQL database name"
  value       = google_sql_database.warehouse.name
}

output "database_user" {
  description = "PostgreSQL application user"
  value       = google_sql_user.warehouse.name
}

output "service_account_email" {
  description = "Runtime service account for Cloud Run"
  value       = google_service_account.orchestrator.email
}

output "seed_command_hint" {
  description = "How to seed Cloud SQL after terraform apply"
  value       = "See docs/gcp-demo.md — run scripts/seed_postgres.py with DATABASE_URL from Secret Manager"
}
