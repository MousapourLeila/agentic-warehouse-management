resource "google_service_account" "orchestrator" {
  account_id   = "warehouse-orchestrator"
  display_name = "Warehouse Orchestrator (Cloud Run)"
}

resource "google_project_iam_member" "orchestrator_cloudsql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.orchestrator.email}"
}

resource "google_project_iam_member" "orchestrator_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.orchestrator.email}"
}

resource "google_secret_manager_secret" "database_url" {
  secret_id = "warehouse-database-url"

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_version" "database_url" {
  secret = google_secret_manager_secret.database_url.id
  secret_data = format(
    "postgresql://%s:%s@/%s?host=/cloudsql/%s",
    google_sql_user.warehouse.name,
    random_password.db_password.result,
    google_sql_database.warehouse.name,
    google_sql_database_instance.warehouse.connection_name,
  )
}

resource "google_secret_manager_secret_iam_member" "orchestrator_database_url" {
  secret_id = google_secret_manager_secret.database_url.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.orchestrator.email}"
}
