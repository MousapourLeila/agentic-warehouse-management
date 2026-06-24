"""Tests for application settings."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "src"))

from warehouse.config import (  # noqa: E402
    PROJECT_ROOT,
    Settings,
    find_project_root,
    get_db_path,
    get_settings,
    reset_settings,
)


def test_find_project_root():
    root = find_project_root()
    assert (root / "pyproject.toml").is_file()
    assert root == PROJECT_ROOT


def test_default_db_path_under_data_dir(monkeypatch):
    monkeypatch.delenv("WAREHOUSE_DB_PATH", raising=False)
    monkeypatch.delenv("WAREHOUSE_DATA_DIR", raising=False)
    reset_settings()

    settings = get_settings()
    assert settings.db_path == PROJECT_ROOT / "data" / "warehouse.db"
    assert get_db_path() == settings.db_path


def test_db_path_override(monkeypatch, tmp_path):
    custom = tmp_path / "custom.db"
    monkeypatch.setenv("WAREHOUSE_DB_PATH", str(custom))
    reset_settings()

    assert get_db_path() == custom


def test_mcp_command_default():
    settings = Settings()
    command, args = settings.mcp_command()
    assert args == ["-m", "warehouse.mcp_server"]
    assert command  # sys.executable


def test_mcp_command_override(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_COMMAND", "python -m warehouse.mcp_server --debug")
    reset_settings()

    command, args = get_settings().mcp_command()
    assert command == "python"
    assert args == ["-m", "warehouse.mcp_server", "--debug"]
