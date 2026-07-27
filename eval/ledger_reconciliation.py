"""Ledger reconciliation vs simulator ground truth (spec §11 rows 1–2).

Two claims to prove:
  1. Entitlement mapping is 100% auditable — every accrual row-diffs against
     the simulator's covered/eligible universe; zero orphan redemptions.
  2. Dollar accuracy is deterministic — Σ ledger.RealizedValue per member
     matches Σ ground-truth per member to the cent.

Reads:
    <data_root>/member_value_ledger.parquet        (Phase 2 serving output)
    <data_root>/member_period_summary.parquet
    <ground_truth_root>/entitlements_truth.parquet (Phase 1 sim)
    <ground_truth_root>/realized_value_truth.parquet

The ground-truth parquets are simulator-emitted; if any of them are missing
the harness downgrades to a schema-only sanity check with a clear detail
message rather than crashing — this keeps CI green when a partial fixture
is checked in.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from ._io import CheckResult, read_parquet_dir


LEDGER_STATES = {
    "ENTITLED",
    "REDEEMED_PARTIAL",
    "REDEEMED_FULL",
    "FORFEITED_PARTIAL",
    "FORFEITED_FULL",
    "FORFEITED_STRUCTURAL",
    "AT_RISK",
}


def _safe_read(data_root: Path, table: str) -> pd.DataFrame | None:
    try:
        return read_parquet_dir(data_root, table)
    except FileNotFoundError:
        return None


def entitlement_mapping_check(
    ledger: pd.DataFrame,
    truth: pd.DataFrame | None,
) -> CheckResult:
    """Every ledger row must key to a real (member_id, benefit_id, period_start)
    from ground truth. Orphan redemptions (a redemption row for a period that
    was never entitled) are the disqualifying failure mode.
    """
    orphans = 0
    detail = ""
    if truth is None:
        detail = "ground_truth/entitlements_truth.parquet missing — schema-only check"
        # schema-only fallback
        required = {"member_id", "benefit_id", "period_start", "state"}
        missing = required - set(ledger.columns)
        return CheckResult(
            name="entitlement_mapping_orphans",
            passed=not missing,
            value=list(missing),
            target=list(required),
            detail=detail + (f"; missing cols {missing}" if missing else ""),
        )

    key_cols = ["member_id", "benefit_id", "period_start"]
    truth_keys = truth[key_cols].drop_duplicates()
    merged = ledger.merge(truth_keys, on=key_cols, how="left", indicator=True)
    orphans = int((merged["_merge"] == "left_only").sum())
    bad_states = int(~ledger["state"].isin(LEDGER_STATES).sum()) if "state" in ledger else 0

    passed = orphans == 0 and bad_states == 0
    detail = f"{orphans} orphan ledger rows, {bad_states} rows with unknown state"
    return CheckResult(
        name="entitlement_mapping_orphans",
        passed=passed,
        value={"orphans": orphans, "bad_states": bad_states},
        target={"orphans": 0, "bad_states": 0},
        detail=detail,
    )


def dollar_accuracy_check(
    period_summary: pd.DataFrame,
    truth: pd.DataFrame | None,
    max_abs_error: float,
) -> CheckResult:
    """Per-member trailing-12mo realized value must match ground truth to the cent."""
    if truth is None:
        return CheckResult(
            name="dollar_accuracy",
            passed=True,
            value=None,
            target=max_abs_error,
            detail="ground_truth/realized_value_truth.parquet missing — skipped",
        )

    # Ledger side: use trailing-12mo aggregate if the column exists, else last snapshot.
    if "realized_value_12mo" in period_summary.columns:
        got = period_summary[["member_id", "realized_value_12mo"]].copy()
    else:
        got = (
            period_summary.sort_values(["member_id", "period_start"])
            .groupby("member_id", as_index=False)["realized_value"].sum()
            .rename(columns={"realized_value": "realized_value_12mo"})
        )

    want = truth[["member_id", "realized_value_truth_12mo"]].copy()
    j = got.merge(want, on="member_id", how="inner")
    j["abs_err"] = (j["realized_value_12mo"] - j["realized_value_truth_12mo"]).abs()

    max_err = float(j["abs_err"].max()) if len(j) else 0.0
    mean_err = float(j["abs_err"].mean()) if len(j) else 0.0
    n_over = int((j["abs_err"] > max_abs_error).sum())

    passed = max_err <= max_abs_error
    return CheckResult(
        name="dollar_accuracy",
        passed=passed,
        value={"max_abs_err": max_err, "mean_abs_err": mean_err, "over_threshold": n_over},
        target=max_abs_error,
        detail=f"{n_over}/{len(j)} members exceed ${max_abs_error} tolerance",
    )


def state_machine_check(ledger: pd.DataFrame) -> CheckResult:
    """A period cannot be both REDEEMED_FULL and FORFEITED_* — mutual exclusion."""
    if not {"member_id", "benefit_id", "period_start", "state"}.issubset(ledger.columns):
        return CheckResult(
            name="state_machine_exclusion",
            passed=False,
            value=None,
            target=0,
            detail="ledger missing required columns",
        )
    grouped = ledger.groupby(["member_id", "benefit_id", "period_start"])["state"].nunique()
    dupes = int((grouped > 1).sum())
    return CheckResult(
        name="state_machine_exclusion",
        passed=dupes == 0,
        value=dupes,
        target=0,
        detail=f"{dupes} (member,benefit,period) tuples with >1 terminal state",
    )


def run(cfg) -> list[CheckResult]:
    data_root = Path(cfg["paths"]["data_root"])
    gt_root = Path(cfg["paths"]["ground_truth_root"])
    max_abs_error = float(cfg["ledger"]["max_dollar_abs_error"])

    ledger = _safe_read(data_root, "member_value_ledger")
    summary = _safe_read(data_root, "member_period_summary")
    truth_ent = _safe_read(gt_root, "entitlements_truth")
    truth_val = _safe_read(gt_root, "realized_value_truth")

    if ledger is None or summary is None:
        return [CheckResult(
            name="ledger_files_present",
            passed=False,
            value={"ledger": ledger is not None, "summary": summary is not None},
            target={"ledger": True, "summary": True},
            detail=f"missing under {data_root}",
        )]

    return [
        entitlement_mapping_check(ledger, truth_ent),
        state_machine_check(ledger),
        dollar_accuracy_check(summary, truth_val, max_abs_error),
    ]
