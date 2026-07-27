"""End-to-end evaluation runner.

    python -m eval.run_all --config eval/config.yaml --data data/demo \
        --models models/demo --reports reports

Exit code is the number of failing checks (0 = green). CI uses this directly.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import (
    _io,
    api_latency,
    fairness,
    ledger_reconciliation,
    metrics_m1,
    metrics_m2,
    metrics_m3,
    nudge_evaluation,
    report,
)


DEFAULT_MODULES = [
    ("ledger", ledger_reconciliation.run),
    ("m1",      metrics_m1.run),
    ("m2",      metrics_m2.run),
    ("m3",      metrics_m3.run),
    ("nudge",   nudge_evaluation.run),
    ("api",     api_latency.run),
    ("fairness", fairness.run),
]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--data", default=None, help="override paths.data_root")
    ap.add_argument("--ground-truth", default=None, help="override paths.ground_truth_root")
    ap.add_argument("--models", default=None, help="override paths.models_root")
    ap.add_argument("--reports", default=None, help="override paths.reports_root")
    ap.add_argument("--api-url", default=None, help="override paths.api_base_url")
    ap.add_argument("--only", nargs="*", default=None,
                    help=f"subset of modules to run: {[n for n,_ in DEFAULT_MODULES]}")
    ap.add_argument("--strict", action="store_true",
                    help="exit non-zero on any failure (default: exit=count of failures)")
    args = ap.parse_args(argv)

    cfg = _io.EvalConfig.load(args.config)
    # Apply CLI overrides.
    for k_cli, k_cfg in (("data", "data_root"),
                        ("ground_truth", "ground_truth_root"),
                        ("models", "models_root"),
                        ("reports", "reports_root"),
                        ("api_url", "api_base_url")):
        v = getattr(args, k_cli)
        if v:
            cfg.raw["paths"][k_cfg] = v

    modules = DEFAULT_MODULES if not args.only else [m for m in DEFAULT_MODULES if m[0] in args.only]
    print(f"Running eval modules: {[n for n,_ in modules]}")
    all_checks = []
    for name, fn in modules:
        try:
            print(f"  → {name}")
            all_checks.extend(fn(cfg))
        except Exception as e:                                         # noqa: BLE001
            from ._io import CheckResult
            all_checks.append(CheckResult(
                name=f"{name}_module_exception",
                passed=False, value=type(e).__name__,
                target="no exceptions", detail=str(e)[:400],
            ))

    md_path, json_path = report.write_report(all_checks, cfg["paths"]["reports_root"])
    print(f"\nReport written to:\n  {md_path}\n  {json_path}\n")

    summary = report.summarize(all_checks)
    print(f"{summary['passed']} passed · {summary['failed']} failed · "
          f"{summary['skipped']} skipped (out of {summary['total']} total).")

    real_failures = [c for c in all_checks if not c.passed and not c.skipped]
    if real_failures:
        print("Failing checks:")
        for c in real_failures:
            print(f"  ❌  {c.name} — {c.detail}")
    if summary['skipped']:
        print(f"({summary['skipped']} checks skipped because their inputs "
              "are not yet materialized — expected in CI without fixtures.)")
    return 1 if (args.strict and real_failures) else len(real_failures)


if __name__ == "__main__":
    sys.exit(main())
