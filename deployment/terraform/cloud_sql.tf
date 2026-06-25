resource "random_password" "db_password" {
  length  = 24
  special = false
}

resource "google_sql_database_instance" "warehouse" {
  name             = "warehouse-db-${var.environment}"
  database_version = "POSTGRES_15"
  region           = var.region

  settings {
    tier = var.cloud_sql_tier

    ip_configuration {
      # Demo: public IP satisfies GCP connectivity requirement. Cloud Run still
      # connects via the built-in /cloudsql unix socket; laptop seeding uses Auth Proxy.
      ipv4_enabled = true
    }

    backup_configuration {
      enabled = false
    }
  }

  deletion_protection = false

  depends_on = [google_project_service.required]
}

resource "google_sql_database" "warehouse" {
  name     = var.database_name
  instance = google_sql_database_instance.warehouse.name
}

resource "google_sql_user" "warehouse" {
  name     = var.database_user
  instance = google_sql_database_instance.warehouse.name
  password = random_password.db_password.result
}
