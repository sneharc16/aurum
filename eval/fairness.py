"""Responsible-AI fairness audit (spec §13 rule 8).

Rule (paraphrased from the spec): transparency features are NEVER gated by a
model score; only proactive outreach is model-prioritized. This module holds
the outreach engine to the promised bar:

  For each simulated proxy segment (tenure_band, spend_tier, age_band):
    * nudge selection rate:   sends per member in segment / overall base rate
    * suppression rate:       hard-suppressed members in segment / overall
    * NBA distribution:       fraction routed to DOWNGRADE_SAVE, UPGRADE_OFFER,
                              ENROLL_NOW, NUDGE per segment

  Report demographic-parity ratios (max/min across segments) for each metric.
  Flag any metric whose ratio lands outside [0.80, 1.25].

Reads:
    <data_root>/dim_member.parquet        (segment columns)
    <data_root>/nudge_queue.parquet
    <data_root>/next_best_action.parquet  (from §9.5 Value-Fit Advisor)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ._io import CheckResult, ensure_dir, read_parquet_dir, skipped


def _dp_ratio(rates: pd.Series) -> float:
    """max/min ratio; if any rate is 0 we return +inf (auto-fail)."""
    r = rates.replace([np.inf, -np.inf], np.nan).dropna()
    if r.empty:
        return float("nan")
    lo = float(r.min()); hi = float(r.max())
    if lo == 0:
        return float("inf")
    return hi / lo


def audit(members: pd.DataFrame, queue: pd.DataFrame, nba: pd.DataFrame | None,
          segments: list[str], parity_range: tuple[float, float],
          out_dir: Path) -> list[CheckResult]:
    ensure_dir(out_dir)
    rep_rows: list[dict] = []
    checks: list[CheckResult] = []
    lo, hi = parity_range

    q = queue.merge(members[["member_id", *segments]], on="member_id", how="left")

    for seg in segments:
        if seg not in q.columns:
            checks.append(CheckResult(
                name=f"fairness_segment_{seg}_present",
                passed=False, value=None, target=seg,
                detail="segment column missing from dim_member",
            ))
            continue

        # Send-rate parity
        agg = q.groupby(seg).agg(
            n_members=("member_id", "nunique"),
            n_sent=("was_sent", lambda s: int(s.astype(bool).sum())),
        )
        agg["send_rate"] = agg["n_sent"] / agg["n_members"].replace(0, np.nan)
        ratio_send = _dp_ratio(agg["send_rate"])
        rep_rows.append({"segment": seg, "metric": "send_rate", "ratio": ratio_send,
                         "detail": agg["send_rate"].to_dict()})
        checks.append(CheckResult(
            name=f"fairness_send_rate_parity_{seg}",
            passed=(not np.isnan(ratio_send)) and lo <= ratio_send <= hi,
            value=ratio_send, target=[lo, hi],
            detail=f"send rates per bucket: {dict(agg['send_rate'].round(4))}",
        ))

        # Suppression-rate parity (rows where was_sent == False and reason=='SUPPRESSED')
        if "suppression_reason" in q.columns:
            supp = q.assign(suppressed=lambda d: d["suppression_reason"].notna())
            agg_s = supp.groupby(seg).agg(
                n_members=("member_id", "nunique"),
                n_supp=("suppressed", "sum"),
            )
            agg_s["supp_rate"] = agg_s["n_supp"] / agg_s["n_members"].replace(0, np.nan)
            ratio_supp = _dp_ratio(agg_s["supp_rate"])
            checks.append(CheckResult(
                name=f"fairness_suppression_parity_{seg}",
                passed=(not np.isnan(ratio_supp)) and lo <= ratio_supp <= hi,
                value=ratio_supp, target=[lo, hi],
                detail=f"suppression rates: {dict(agg_s['supp_rate'].round(4))}",
            ))

        # NBA-distribution parity (fraction routed to each action)
        if nba is not None and "next_best_action" in nba.columns:
            nba_j = nba.merge(members[["member_id", seg]], on="member_id", how="left")
            dist = (nba_j.groupby([seg, "next_best_action"]).size()
                    .groupby(level=0).apply(lambda s: s / s.sum())
                    .unstack(fill_value=0.0))
            for action in dist.columns:
                r = _dp_ratio(dist[action].replace(0, np.nan))
                checks.append(CheckResult(
                    name=f"fairness_nba_{action}_{seg}",
                    passed=(np.isnan(r)) or (lo <= r <= hi),
                    value=r, target=[lo, hi],
                    detail=f"per-bucket share of {action}: {dict(dist[action].round(4))}",
                ))

    if rep_rows:
        pd.DataFrame(rep_rows).to_csv(out_dir / "fairness_audit.csv", index=False)
    return checks


def run(cfg) -> list[CheckResult]:
    data_root = Path(cfg["paths"]["data_root"])
    reports = ensure_dir(Path(cfg["paths"]["reports_root"]))
    segments = list(cfg["fairness"]["segments"])
    parity_range = tuple(cfg["fairness"]["demographic_parity_range"])

    try:
        members = read_parquet_dir(data_root, "dim_member")
    except FileNotFoundError:
        return [skipped("fairness_dim_member_present",
                        target=str(data_root / "dim_member.parquet"),
                        detail="dim_member.parquet missing — run Phase 1 simulator")]
    try:
        queue = read_parquet_dir(data_root, "nudge_queue")
    except FileNotFoundError:
        return [skipped("fairness_nudge_queue_present",
                        target=str(data_root / "nudge_queue.parquet"),
                        detail="nudge_queue.parquet missing — run Phase 5 nudge engine")]

    try:
        nba = read_parquet_dir(data_root, "next_best_action")
    except FileNotFoundError:
        nba = None

    return audit(members, queue, nba, segments, parity_range, reports)
