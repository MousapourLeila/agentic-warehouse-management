from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PACKAGE_DIR = Path(__file__).resolve().parent


def find_project_root(*, anchor: Path | None = None) -> Path:
    """Walk up from *anchor* until pyproject.toml is found."""
    start = anchor or _PACKAGE_DIR
    for directory in (start, *start.parents):
        if (directory / "pyproject.toml").is_file():
            return directory
    raise RuntimeError("Could not locate project root (missing pyproject.toml)")


PROJECT_ROOT = find_project_root(anchor=_PACKAGE_DIR)
SRC_ROOT = PROJECT_ROOT / "src"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_file_ignore_missing=True,
        extra="ignore",
    )

    warehouse_data_dir: Path | None = Field(
        default=None,
        validation_alias="WAREHOUSE_DATA_DIR",
        description="Directory for SQLite data files (default: <project>/data).",
    )
    warehouse_db_path: Path | None = Field(
        default=None,
        validation_alias="WAREHOUSE_DB_PATH",
        description="SQLite database file path (default: <data_dir>/warehouse.db).",
    )
    warehouse_traces_dir: Path | None = Field(
        default=None,
        validation_alias="WAREHOUSE_TRACES_DIR",
        description="Orchestrator trace output directory.",
    )
    mcp_server_command: str | None = Field(
        default=None,
        validation_alias="MCP_SERVER_COMMAND",
        description="Override MCP server spawn command (executable plus args).",
    )
    llm_provider: str = Field(
        default="gemini",
        validation_alias="LLM_PROVIDER",
        description="LLM backend: gemini, vertex, openai, local, or mock.",
    )
    llm_model: str | None = Field(
        default=None,
        validation_alias="LLM_MODEL",
        description="Override model name for the selected LLM provider.",
    )
    gemini_api_key: str | None = Field(
        default=None,
        validation_alias="GEMINI_API_KEY",
        description="Google AI Studio API key for Gemini.",
    )
    gcp_project: str | None = Field(
        default=None,
        validation_alias="GCP_PROJECT",
        description="GCP project ID (Vertex AI).",
    )
    gcp_region: str = Field(
        default="europe-west2",
        validation_alias="GCP_REGION",
        description="GCP region for Vertex AI.",
    )
    vertex_model: str = Field(
        default="gemini-2.0-flash-001",
        validation_alias="VERTEX_MODEL",
        description="Vertex AI Gemini model name.",
    )
    openai_api_key: str | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
        description="OpenAI API key.",
    )
    openai_model: str = Field(
        default="gpt-4.1-mini",
        validation_alias="OPENAI_MODEL",
        description="OpenAI model name.",
    )
    local_llm_endpoint: str = Field(
        default="http://127.0.0.1:8001/v1/chat/completions",
        validation_alias="LOCAL_LLM_ENDPOINT",
        description="Local OpenAI-style chat completions URL.",
    )

    @field_validator(
        "warehouse_data_dir",
        "warehouse_db_path",
        "warehouse_traces_dir",
        "llm_model",
        "gemini_api_key",
        "gcp_project",
        "openai_api_key",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if value == "":
            return None
        return value

    @field_validator("mcp_server_command", mode="before")
    @classmethod
    def _strip_mcp_command(cls, value: object) -> object:
        if value is None or value == "":
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @property
    def data_dir(self) -> Path:
        return self.warehouse_data_dir or (PROJECT_ROOT / "data")

    @property
    def db_path(self) -> Path:
        return self.warehouse_db_path or (self.data_dir / "warehouse.db")

    @property
    def traces_dir(self) -> Path:
        return self.warehouse_traces_dir or (PROJECT_ROOT / "examples" / "orchestrator")

    def mcp_command(self) -> tuple[str, list[str]]:
        """Return subprocess command and args for spawning the MCP server."""
        if self.mcp_server_command:
            parts = self.mcp_server_command.split()
            if not parts:
                raise ValueError("MCP_SERVER_COMMAND must not be empty.")
            return parts[0], parts[1:]
        return sys.executable, ["-m", "mcp_server"]

    def mcp_subprocess_env(self) -> dict[str, str]:
        """Environment for MCP server subprocess (package path + data config)."""
        env = {**os.environ}
        src = str(SRC_ROOT)
        existing = env.get("PYTHONPATH", "")
        if src not in existing.split(os.pathsep):
            env["PYTHONPATH"] = f"{src}{os.pathsep}{existing}" if existing else src
        env.setdefault("WAREHOUSE_DB_PATH", str(self.db_path))
        return env


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings() -> None:
    """Clear cached settings (use in tests after changing environment variables)."""
    get_settings.cache_clear()


def get_data_dir() -> Path:
    return get_settings().data_dir


def get_db_path() -> Path:
    return get_settings().db_path


def get_traces_dir() -> Path:
    return get_settings().traces_dir


def get_mcp_server_command() -> tuple[str, list[str]]:
    return get_settings().mcp_command()


def mcp_subprocess_env() -> dict[str, str]:
    return get_settings().mcp_subprocess_env()
