"""Tests for application settings."""

from __future__ import annotations

from app.config import (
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
    assert args == ["-m", "mcp_server"]
    assert command  # sys.executable


def test_mcp_command_override(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_COMMAND", "python -m mcp_server --debug")
    reset_settings()

    command, args = get_settings().mcp_command()
    assert command == "python"
    assert args == ["-m", "mcp_server", "--debug"]


def test_llm_provider_from_env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    reset_settings()

    assert get_settings().llm_provider == "mock"

    from app.integrations.llm_client import LLMClient

    client = LLMClient()
    assert client._provider == "mock"


def test_llm_provider_from_dotenv(monkeypatch):
    """Project .env should supply LLM settings when shell env is unset."""
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    reset_settings()

    settings = get_settings()
    assert settings.llm_provider in {"mock", "gemini", "vertex", "openai", "local"}

    from app.integrations.llm_client import LLMClient

    if settings.llm_provider == "mock":
        client = LLMClient()
        assert client._provider == "mock"
    elif settings.llm_provider == "gemini" and settings.gemini_api_key:
        client = LLMClient()
        assert client._provider == "gemini"
