"""FastAPI application for pre-materialized AURUM serving data."""

from __future__ import annotations

from typing import Any


def create_app(*args: Any, **kwargs: Any) -> Any:
    """Import FastAPI lazily so data tooling remains an optional install."""

    from api.app import create_app as factory

    return factory(*args, **kwargs)


__all__ = ["create_app"]
