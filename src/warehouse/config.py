from __future__ import annotations

import os
from pathlib import Path

# Repository root (parent of `src/`)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def get_data_dir() -> Path:
    return Path(os.getenv("WAREHOUSE_DATA_DIR", PROJECT_ROOT / "data"))


def get_db_path() -> Path:
    override = os.getenv("WAREHOUSE_DB_PATH")
    if override:
        return Path(override)
    return get_data_dir() / "warehouse.db"


def get_traces_dir() -> Path:
    return Path(
        os.getenv("WAREHOUSE_TRACES_DIR", PROJECT_ROOT / "examples" / "orchestrator")
    )


def get_mcp_server_command() -> tuple[str, list[str]]:
    """Return subprocess command and args for spawning the MCP server."""
    override = os.getenv("MCP_SERVER_COMMAND")
    if override:
        parts = override.split()
        return parts[0], parts[1:]
    return "python", ["-m", "warehouse.mcp_server"]
