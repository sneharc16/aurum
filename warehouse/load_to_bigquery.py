"""Load chunked AURUM Parquet tables into pre-created BigQuery tables."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Sequence

import pandas as pd

from warehouse.bq_schema import TABLE_SCHEMAS, Field

SAFE_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,127}$")


def _bigquery_schema(fields: tuple[Field, ...]) -> list[object]:
    try:
        from google.cloud import bigquery
    except ImportError as exc:
        raise RuntimeError(
            "BigQuery support is optional. Install with: pip install -e '.[warehouse]'"
        ) from exc
    return [
        bigquery.SchemaField(field.name, field.field_type, mode=field.mode)
        for field in fields
    ]


def _validate_identifier(value: str, label: str) -> str:
    if not SAFE_IDENTIFIER.fullmatch(value):
        raise ValueError(f"Unsafe {label}: {value!r}")
    return value


def load_dataset(
    input_root: Path,
    project: str,
    dataset: str = "aurum",
) -> dict[str, int]:
    """Load every known raw table with explicit schema and dispositions."""

    try:
        from google.cloud import bigquery
    except ImportError as exc:
        raise RuntimeError(
            "BigQuery support is optional. Install with: pip install -e '.[warehouse]'"
        ) from exc

    project = _validate_identifier(project, "project")
    dataset = _validate_identifier(dataset, "dataset")
    root = input_root.resolve() / "raw"
    if not root.is_dir():
        raise FileNotFoundError(f"Raw dataset directory does not exist: {root}")

    client = bigquery.Client(project=project)
    loaded: dict[str, int] = {}
    for table_name, fields in TABLE_SCHEMAS.items():
        parts = sorted((root / table_name).glob("*.parquet"))
        if not parts:
            continue
        table_id = f"{project}.{dataset}.{table_name}"
        row_count = 0
        for part_number, part in enumerate(parts):
            frame = pd.read_parquet(part)
            schema_names = [field.name for field in fields]
            missing = sorted(set(schema_names) - set(frame.columns))
            if missing:
                raise ValueError(f"{part} is missing required schema columns: {missing}")
            frame = frame.loc[:, schema_names]
            job_config = bigquery.LoadJobConfig(
                schema=_bigquery_schema(fields),
                source_format=bigquery.SourceFormat.PARQUET,
                write_disposition=(
                    bigquery.WriteDisposition.WRITE_TRUNCATE
                    if part_number == 0
                    else bigquery.WriteDisposition.WRITE_APPEND
                ),
            )
            client.load_table_from_dataframe(
                frame,
                table_id,
                job_config=job_config,
            ).result()
            row_count += len(frame)
        loaded[table_name] = row_count
    return loaded


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="GCP project ID.")
    parser.add_argument("--dataset", default="aurum", help="BigQuery dataset.")
    parser.add_argument("--input", type=Path, required=True, help="Simulator output root.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    loaded = load_dataset(args.input, args.project, args.dataset)
    for table, count in sorted(loaded.items()):
        print(f"{table}: {count:,} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
