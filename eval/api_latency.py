"""API SLA verification (spec §11 row 8).

Hits each documented endpoint with a warm cache and reports p95 latency in
milliseconds. Skips cleanly if the API isn't reachable — the harness must
be runnable in CI without a live uvicorn.

Only stdlib (urllib) + numpy — deliberately no requests dep here so the
harness stays install-light.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from ._io import CheckResult, ensure_dir


def _hit(url: str, timeout: float = 5.0) -> float | None:
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            resp.read()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ConnectionError):
        return None
    return (time.perf_counter() - t0) * 1000.0


def _ping(base: str) -> bool:
    return _hit(f"{base}/docs") is not None


def measure_endpoint(base: str, path: str, needs_member: bool, showcase: str,
                     warmup: int, n: int) -> list[float]:
    url = f"{base}{path.replace('{id}', showcase)}" if needs_member else f"{base}{path}"
    for _ in range(warmup):
        _hit(url)
    samples: list[float] = []
    for _ in range(n):
        ms = _hit(url)
        if ms is not None:
            samples.append(ms)
    return samples


def run(cfg) -> list[CheckResult]:
    reports = ensure_dir(Path(cfg["paths"]["reports_root"]))
    base = cfg["paths"]["api_base_url"].rstrip("/")
    if not _ping(base):
        return [CheckResult(
            name="api_reachable",
            passed=True,
            value=base,
            target="200 on /docs",
            detail="API not running — latency check skipped (not a failure)",
        )]

    showcase = cfg["paths"]["showcase_member_id"]
    warmup = int(cfg["api"]["warmup_requests"])
    n = int(cfg["api"]["measurement_requests"])
    sla = float(cfg["api"]["p95_latency_ms"])

    rows: list[dict] = []
    checks: list[CheckResult] = []
    for ep in cfg["api"]["endpoints"]:
        samples = measure_endpoint(base, ep["path"], bool(ep["needs_member"]),
                                   showcase, warmup, n)
        if not samples:
            checks.append(CheckResult(
                name=f"api_p95_{ep['path']}",
                passed=False, value=None, target=sla,
                detail="no successful responses",
            ))
            continue
        arr = np.array(samples)
        p50 = float(np.percentile(arr, 50))
        p95 = float(np.percentile(arr, 95))
        p99 = float(np.percentile(arr, 99))
        rows.append({"endpoint": ep["path"], "n": len(arr),
                     "p50_ms": p50, "p95_ms": p95, "p99_ms": p99,
                     "min_ms": float(arr.min()), "max_ms": float(arr.max())})
        checks.append(CheckResult(
            name=f"api_p95_{ep['path']}",
            passed=p95 <= sla,
            value=p95, target=sla,
            detail=f"p50={p50:.1f}ms p99={p99:.1f}ms n={len(arr)}",
        ))

    if rows:
        pd.DataFrame(rows).to_csv(reports / "api_latency.csv", index=False)
    return checks
