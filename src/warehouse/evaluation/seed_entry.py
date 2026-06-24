"""Entry point for warehouse-seed console script."""

from __future__ import annotations

import runpy
from pathlib import Path


def main() -> None:
    script = Path(__file__).resolve().parents[3] / "scripts" / "seed_database.py"
    runpy.run_path(str(script), run_name="__main__")
