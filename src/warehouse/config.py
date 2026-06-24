from __future__ import annotations

import os
import sys
from pathlib import Path

# Repository root (parent of `src/`)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_ROOT = PROJECT_ROOT / "src"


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
    return sys.executable, ["-m", "warehouse.mcp_server"]


def mcp_subprocess_env() -> dict[str, str]:
    """Environment for MCP server subprocess (package path + data config)."""
    env = {**os.environ}
    src = str(SRC_ROOT)
    existing = env.get("PYTHONPATH", "")
    if src not in existing.split(os.pathsep):
        env["PYTHONPATH"] = f"{src}{os.pathsep}{existing}" if existing else src
    env.setdefault("WAREHOUSE_DB_PATH", str(get_db_path()))
    return env
