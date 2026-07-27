"""Shared IO helpers for the eval harness.

Keep this module dependency-light: pandas + pathlib + yaml only. No sklearn/xgboost
here so that unit tests can import config without pulling ML heavyweights.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import yaml


@dataclass(frozen=True)
class EvalConfig:
    raw: dict[str, Any]

    @classmethod
    def load(cls, path: str | Path | None = None) -> "EvalConfig":
        p = Path(path) if path else Path(__file__).with_name("config.yaml")
        with p.open("r", encoding="utf-8") as fh:
            return cls(raw=yaml.safe_load(fh))

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.raw.get(key, default)


def read_parquet_dir(root: str | Path, table: str) -> pd.DataFrame:
    """Read every ``*.parquet`` under ``root/table/`` (chunked writer output).

    Accepts either a directory of chunks or a single ``.parquet`` file at
    ``root/table.parquet`` (older simulator layout).
    """
    root = Path(root)
    d = root / table
    if d.is_dir():
        parts = sorted(d.glob("*.parquet"))
        if not parts:
            raise FileNotFoundError(f"no parquet chunks under {d}")
        return pd.concat((pd.read_parquet(p) for p in parts), ignore_index=True)
    single = root / f"{table}.parquet"
    if single.exists():
        return pd.read_parquet(single)
    raise FileNotFoundError(f"neither {d}/ nor {single} exists")


def write_json(path: str | Path, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, default=str)


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class CheckResult:
    """Standardized pass/fail/skip row for the final report.

    * passed=True, skipped=False  → ✅ real pass
    * passed=True, skipped=True   → ⏭  skipped (inputs absent, not a failure)
    * passed=False, skipped=False → ❌ real failure
    """
    name: str
    passed: bool
    value: Any
    target: Any
    detail: str = ""
    artifacts: list[str] = field(default_factory=list)
    skipped: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": bool(self.passed),
            "skipped": bool(self.skipped),
            "value": _jsonable(self.value),
            "target": _jsonable(self.target),
            "detail": self.detail,
            "artifacts": self.artifacts,
        }


def skipped(name: str, detail: str, target: Any = None) -> "CheckResult":
    """Convenience constructor: a check whose inputs weren't present."""
    return CheckResult(
        name=name, passed=True, skipped=True,
        value=None, target=target, detail=detail,
    )


def _jsonable(x: Any) -> Any:
    try:
        json.dumps(x)
        return x
    except (TypeError, ValueError):
        return str(x)


def flatten_checks(checks: Iterable[CheckResult]) -> pd.DataFrame:
    return pd.DataFrame([c.to_dict() for c in checks])
