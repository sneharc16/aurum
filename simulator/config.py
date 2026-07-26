"""Validated configuration for deterministic simulator runs."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd


FULL_START = pd.Timestamp("2024-07-01")
FULL_END = pd.Timestamp("2026-06-30")


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    """Runtime controls for a synthetic AURUM dataset.

    A single seed controls the run. Each member chunk receives an independent
    ``SeedSequence`` child, so rerunning the same configuration produces
    byte-equivalent table values even when execution is resumed by chunk.
    """

    n_members: int = 50_000
    start_date: pd.Timestamp = FULL_START
    end_date: pd.Timestamp = FULL_END
    seed: int = 42
    chunk_size: int = 1_000
    output_dir: Path = Path("data/full")
    profile: str = "full"
    write_parquet: bool = True

    def __post_init__(self) -> None:
        start = pd.Timestamp(self.start_date).normalize()
        end = pd.Timestamp(self.end_date).normalize()
        output = Path(self.output_dir)
        object.__setattr__(self, "start_date", start)
        object.__setattr__(self, "end_date", end)
        object.__setattr__(self, "output_dir", output)

        if self.n_members < 1:
            raise ValueError("n_members must be positive")
        if self.chunk_size < 1:
            raise ValueError("chunk_size must be positive")
        if end < start:
            raise ValueError("end_date must be on or after start_date")
        if self.profile not in {"test", "demo", "full", "custom"}:
            raise ValueError("profile must be test, demo, full, or custom")

    @property
    def months(self) -> pd.DatetimeIndex:
        """Month-start timestamps in the inclusive simulation interval."""

        return pd.date_range(
            self.start_date.to_period("M").start_time,
            self.end_date.to_period("M").start_time,
            freq="MS",
        )

    @property
    def n_months(self) -> int:
        return len(self.months)

    @classmethod
    def for_profile(
        cls,
        profile: str,
        *,
        output_dir: Path | str | None = None,
        seed: int = 42,
    ) -> SimulationConfig:
        """Create a calibrated full, demo, or unit-test configuration."""

        profiles: dict[str, dict[str, object]] = {
            "full": {
                "n_members": 50_000,
                "start_date": FULL_START,
                "end_date": FULL_END,
                "chunk_size": 1_000,
                "output_dir": Path("data/full"),
            },
            "demo": {
                "n_members": 1_500,
                "start_date": pd.Timestamp("2025-07-01"),
                "end_date": FULL_END,
                "chunk_size": 500,
                "output_dir": Path("data/demo"),
            },
            "test": {
                "n_members": 120,
                "start_date": pd.Timestamp("2026-01-01"),
                "end_date": pd.Timestamp("2026-06-30"),
                "chunk_size": 120,
                "output_dir": Path("data/test"),
                "write_parquet": False,
            },
        }
        if profile not in profiles:
            raise ValueError(f"Unknown profile: {profile!r}")
        values = profiles[profile]
        config = cls(profile=profile, seed=seed, **values)
        return replace(config, output_dir=Path(output_dir)) if output_dir is not None else config

    def with_overrides(
        self,
        *,
        n_members: int | None = None,
        chunk_size: int | None = None,
        start_date: str | pd.Timestamp | None = None,
        end_date: str | pd.Timestamp | None = None,
        write_parquet: bool | None = None,
    ) -> SimulationConfig:
        """Return a validated copy with CLI or test overrides."""

        return replace(
            self,
            profile="custom" if any(
                value is not None
                for value in (n_members, chunk_size, start_date, end_date)
            ) else self.profile,
            n_members=self.n_members if n_members is None else n_members,
            chunk_size=self.chunk_size if chunk_size is None else chunk_size,
            start_date=self.start_date if start_date is None else pd.Timestamp(start_date),
            end_date=self.end_date if end_date is None else pd.Timestamp(end_date),
            write_parquet=self.write_parquet if write_parquet is None else write_parquet,
        )