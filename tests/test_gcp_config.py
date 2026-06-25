"""Tests for GCP configuration helpers."""

from app.integrations.gcp.config import (
    cloud_sql_connection_name,
    database_url_configured,
    gcp_region,
    is_cloud_sql_configured,
)


def test_cloud_sql_not_configured_by_default(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GCP_PROJECT", raising=False)
    assert not is_cloud_sql_configured()
    assert not database_url_configured()


def test_cloud_sql_configured_with_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@/warehouse?host=/cloudsql/proj:region:inst")
    monkeypatch.setenv("GCP_PROJECT", "demo-project")
    assert is_cloud_sql_configured()
    assert gcp_region() == "europe-west2"


def test_cloud_sql_connection_name(monkeypatch):
    monkeypatch.setenv("CLOUD_SQL_CONNECTION_NAME", "proj:europe-west2:warehouse-db-demo")
    assert cloud_sql_connection_name() == "proj:europe-west2:warehouse-db-demo"
