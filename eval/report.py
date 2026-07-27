"""Report generator: turns a list of CheckResult into Markdown + JSON.

The Markdown is the artifact judges/reviewers actually open; the JSON is what
CI parses to enforce the pass bar. Distinguishes passed / failed / skipped so
CI can green-light a run that hits skips but no real failures.
"""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Iterable

from ._io import CheckResult, ensure_dir


def _badge(c: CheckResult) -> str:
    if c.skipped:
        return "⏭"
    return "✅" if c.passed else "❌"


def render_markdown(checks: Iterable[CheckResult]) -> str:
    checks = list(checks)
    total = len(checks)
    passed = sum(1 for c in checks if c.passed and not c.skipped)
    skipped_n = sum(1 for c in checks if c.skipped)
    failed = sum(1 for c in checks if not c.passed and not c.skipped)
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines: list[str] = []
    lines.append("# AURUM — Phase 8 Evaluation Report")
    lines.append("")
    lines.append(f"_Generated {ts}_")
    lines.append("")
    lines.append(f"**{passed} passed · {failed} failed · {skipped_n} skipped** "
                 f"(out of {total} total)")
    lines.append("")
    if skipped_n and not failed:
        lines.append("> Skipped checks are expected when Phase 1–5 outputs "
                     "or trained model artifacts haven't been generated yet. "
                     "They do not indicate a real failure.")
        lines.append("")
    lines.append("| Check | Status | Value | Target | Detail |")
    lines.append("| --- | :---: | --- | --- | --- |")
    for c in checks:
        v = _short(c.value); t = _short(c.target); d = c.detail.replace("|", "\\|")
        lines.append(f"| `{c.name}` | {_badge(c)} | {v} | {t} | {d} |")
    lines.append("")
    arts: set[str] = set()
    for c in checks:
        arts.update(c.artifacts)
    if arts:
        lines.append("## Artifacts")
        for a in sorted(arts):
            lines.append(f"- `{a}`")
        lines.append("")
    return "\n".join(lines)


def _short(x) -> str:
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x:.4f}"
    if isinstance(x, dict):
        return "{" + ", ".join(f"{k}={_short(v)}" for k, v in x.items()) + "}"
    if isinstance(x, list):
        return "[" + ", ".join(_short(v) for v in x) + "]"
    return str(x)


def summarize(checks: Iterable[CheckResult]) -> dict:
    checks = list(checks)
    return {
        "total": len(checks),
        "passed": sum(1 for c in checks if c.passed and not c.skipped),
        "failed": sum(1 for c in checks if not c.passed and not c.skipped),
        "skipped": sum(1 for c in checks if c.skipped),
    }


def write_report(checks: Iterable[CheckResult], out_dir: str | Path) -> tuple[Path, Path]:
    checks = list(checks)
    out = ensure_dir(out_dir)
    md_path = out / "evaluation_report.md"
    json_path = out / "evaluation_report.json"
    md_path.write_text(render_markdown(checks), encoding="utf-8")
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump({
            "summary": summarize(checks),
            "checks": [c.to_dict() for c in checks],
        }, fh, indent=2, default=str)
    return md_path, json_path
