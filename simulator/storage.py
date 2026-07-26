"""Chunked, atomic Parquet persistence and run-manifest generation."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from simulator.config import SimulationConfig


def _json_default(value: object) -> object:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Cannot serialize {type(value).__name__}")


class DatasetWriter:
    """Write immutable part files and track table row counts."""

    def __init__(self, root: Path, enabled: bool) -> None:
        self.root = root.resolve()
        self.enabled = enabled
        self.row_counts: dict[str, int] = {}
        self.part_counts: dict[str, int] = {}

    def prepare(self, *, clean: bool = False) -> None:
        if not self.enabled:
            return
        if clean and self.root.exists():
            if self.root == Path("/") or len(self.root.parts) < 3:
                raise ValueError(f"Refusing to clean unsafe output path: {self.root}")
            shutil.rmtree(self.root)
        self.root.mkdir(parents=True, exist_ok=True)

    def write(self, namespace: str, table_name: str, frame: pd.DataFrame) -> None:
        key = f"{namespace}/{table_name}"
        self.row_counts[key] = self.row_counts.get(key, 0) + len(frame)
        if not self.enabled or frame.empty:
            return
        destination = self.root / namespace / table_name
        destination.mkdir(parents=True, exist_ok=True)
        part = self.part_counts.get(key, 0)
        final_path = destination / f"part-{part:05d}.parquet"
        temporary_path = destination / f".part-{part:05d}.tmp.parquet"
        frame.to_parquet(
            temporary_path,
            index=False,
            engine="pyarrow",
            compression="zstd",
        )
        temporary_path.replace(final_path)
        self.part_counts[key] = part + 1

    def write_manifest(
        self,
        config: SimulationConfig,
        quality_metrics: dict[str, object],
        calibrated_intercepts: list[float],
    ) -> None:
        if not self.enabled:
            return
        payload: dict[str, Any] = {
            "project": "AURUM",
            "data_provenance": "SYNTHETIC",
            "schema_version": "0.1.0",
            "config": asdict(config),
            "row_counts": dict(sorted(self.row_counts.items())),
            "quality_metrics": quality_metrics,
            "churn_intercept_by_chunk": calibrated_intercepts,
            "ground_truth_policy": (
                "Evaluation-only. Never permitted as model-training features."
            ),
        }
        manifest = self.root / "manifest.json"
        manifest.write_text(
            json.dumps(payload, indent=2, sort_keys=True, default=_json_default) + "\n",
            encoding="utf-8",
        )