"""Command-line entry point for reproducible AURUM datasets."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from simulator.config import SimulationConfig
from simulator.pipeline import run_simulation


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aurum-simulate",
        description=(
            "Generate synthetic AURUM card-member data. No real customer data is used."
        ),
    )
    parser.add_argument(
        "--profile",
        choices=("test", "demo", "full"),
        default="demo",
        help="Calibrated run size; defaults to demo.",
    )
    parser.add_argument("--output", type=Path, help="Output dataset directory.")
    parser.add_argument("--seed", type=int, default=42, help="Master RNG seed.")
    parser.add_argument("--members", type=int, help="Override member count.")
    parser.add_argument("--chunk-size", type=int, help="Override member chunk size.")
    parser.add_argument("--start-date", help="Override inclusive start date (YYYY-MM-DD).")
    parser.add_argument("--end-date", help="Override inclusive end date (YYYY-MM-DD).")
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Generate in memory and run full integrity validation.",
    )
    parser.add_argument(
        "--clean-output",
        action="store_true",
        help="Remove only the resolved output directory before generating.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = SimulationConfig.for_profile(
        args.profile,
        output_dir=args.output,
        seed=args.seed,
    ).with_overrides(
        n_members=args.members,
        chunk_size=args.chunk_size,
        start_date=args.start_date,
        end_date=args.end_date,
        write_parquet=False if args.no_write else None,
    )
    result = run_simulation(config, clean_output=args.clean_output)
    summary = {
        "profile": config.profile,
        "members": config.n_members,
        "months": config.n_months,
        "seed": config.seed,
        "output_dir": result.output_dir,
        "row_counts": result.row_counts,
        "quality_metrics": result.quality_metrics,
    }
    print(json.dumps(summary, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())