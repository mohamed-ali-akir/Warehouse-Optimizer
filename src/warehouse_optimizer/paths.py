"""Project paths, resolved independently of the current working directory."""

from __future__ import annotations

import os
from pathlib import Path

#: Repository root (``src/warehouse_optimizer/paths.py`` -> two levels up from ``src``).
PROJECT_ROOT = Path(os.environ.get("WO_PROJECT_ROOT", Path(__file__).resolve().parents[2]))
CONFIG_DIR = PROJECT_ROOT / "configs"
RESULTS_DIR = PROJECT_ROOT / "results"
DOCS_IMG_DIR = PROJECT_ROOT / "docs" / "img"
DEFAULT_WAREHOUSE_CONFIG = CONFIG_DIR / "warehouse.yaml"


def resolve(path: str | Path) -> Path:
    """Return ``path`` as is if it exists (or is absolute), else relative to the project root."""
    p = Path(path)
    if p.is_absolute() or p.exists():
        return p
    candidate = PROJECT_ROOT / p
    return candidate if candidate.exists() else p
