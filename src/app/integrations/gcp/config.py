from __future__ import annotations

import os


def gcp_project_id() -> str | None:
    return os.getenv("GCP_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT")


def gcp_region() -> str:
    return os.getenv("GCP_REGION", "europe-west2")


def database_url_configured() -> bool:
    return bool(os.getenv("DATABASE_URL"))


def cloud_sql_connection_name() -> str | None:
    return os.getenv("CLOUD_SQL_CONNECTION_NAME")


def is_cloud_sql_configured() -> bool:
    return database_url_configured()
