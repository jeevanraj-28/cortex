"""Schema migration assets for Cortex."""
from __future__ import annotations

import pathlib

__all__ = ["get_migrations_dir"]


def get_migrations_dir() -> pathlib.Path:
    """Return absolute path to migrations directory."""
    return pathlib.Path(__file__).parent
