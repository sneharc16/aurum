"""Report generator: turns a list of CheckResult into Markdown + JSON.

The Markdown is the artifact judges/reviewers actually open; the JSON is what
CI parses to enforce the pass bar.
"""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Iterable

from ._io import CheckResult, ensure_dir


BADGE = {True: "✅", False: "❌"}


def render_markdown(checks: Iterable[CheckResult]) -> str:
    checks = list(checks)
    total = len(checks)
    passed = sum(1 for c in checks if c.passed)
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines: list[str] = []
    lines.append("# AURUM — Phase 8 Evaluation Report")
    lines.append("")
    lines.append(f"_Generated {ts}_")
    lines.append("")
    lines.append(f"**{passed}/{total} checks passed.**")
    lines.append("")
    lines.append("| Check | Status | Value | Target | Detail |")
    lines.append("| --- | :---: | --- | --- | --- |")
    for c in checks:
        v = _short(c.value); t = _short(c.target); d = c.detail.replace("|", "\\|")
        lines.append(f"| `{c.name}` | {BADGE[c.passed]} | {v} | {t} | {d} |")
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
    if isinstance(x, float):
        return f"{x:.4f}"
    if isinstance(x, dict):
        # compact one-line dict
        return "{" + ", ".join(f"{k}={_short(v)}" for k, v in x.items()) + "}"
    if isinstance(x, list):
        return "[" + ", ".join(_short(v) for v in x) + "]"
    return str(x)


def write_report(checks: Iterable[CheckResult], out_dir: str | Path) -> tuple[Path, Path]:
    checks = list(checks)
    out = ensure_dir(out_dir)
    md_path = out / "evaluation_report.md"
    json_path = out / "evaluation_report.json"
    md_path.write_text(render_markdown(checks), encoding="utf-8")
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump({"checks": [c.to_dict() for c in checks]}, fh, indent=2, default=str)
    return md_path, json_path
