"""Tests for the skipped-check semantics added in the CI hotfix.

Verifies:
* CheckResult round-trips the skipped flag through to_dict()
* skipped() helper produces the right shape
* report.summarize() counts passed/failed/skipped separately
* Markdown badge uses ⏭ for skips, ✅ for passes, ❌ for real failures
"""
from __future__ import annotations

from eval._io import CheckResult, skipped
from eval.report import _badge, render_markdown, summarize


def test_skipped_helper_shape():
    c = skipped("some_check", detail="no data", target=42)
    assert c.name == "some_check"
    assert c.passed is True
    assert c.skipped is True
    assert c.detail == "no data"
    assert c.target == 42
    assert c.value is None


def test_check_result_to_dict_includes_skipped():
    c = CheckResult(name="x", passed=True, value=1, target=1, skipped=True)
    d = c.to_dict()
    assert d["skipped"] is True
    assert d["passed"] is True


def test_check_result_default_not_skipped():
    c = CheckResult(name="x", passed=True, value=1, target=1)
    assert c.skipped is False
    assert c.to_dict()["skipped"] is False


def test_badge_selection():
    assert _badge(CheckResult("x", True, 1, 1)) == "✅"
    assert _badge(CheckResult("x", False, 1, 1)) == "❌"
    assert _badge(skipped("x", detail="")) == "⏭"


def test_summarize_counts():
    checks = [
        CheckResult("a", True, 1, 1),                       # pass
        CheckResult("b", True, 1, 1),                       # pass
        CheckResult("c", False, 0, 1),                      # fail
        skipped("d", detail="no data"),                     # skip
        skipped("e", detail="no model"),                    # skip
    ]
    s = summarize(checks)
    assert s == {"total": 5, "passed": 2, "failed": 1, "skipped": 2}


def test_markdown_renders_skip_banner_when_only_skips():
    checks = [
        CheckResult("a", True, 1, 1),
        skipped("b", detail="no data"),
    ]
    md = render_markdown(checks)
    assert "1 passed · 0 failed · 1 skipped" in md
    assert "Skipped checks are expected" in md
    assert "⏭" in md


def test_markdown_no_skip_banner_when_failures_present():
    checks = [
        CheckResult("a", False, 0, 1),
        skipped("b", detail="no data"),
    ]
    md = render_markdown(checks)
    assert "Skipped checks are expected" not in md
    assert "❌" in md
