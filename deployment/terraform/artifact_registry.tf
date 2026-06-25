resource "google_artifact_registry_repository" "warehouse" {
  location      = var.region
  repository_id = "warehouse"
  description   = "Container images for warehouse orchestrator"
  format        = "DOCKER"

  depends_on = [google_project_service.required]
}
