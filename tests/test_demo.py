"""Unit tests for the demo module.

Tests deliberately avoid Playwright — we exercise the SRT/manifest/overlay
plumbing offline. A separate `--dry-run` smoke is invoked from CI.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from demo.narrator import Narrator, _fmt_srt_time
from demo.overlay import build_overlay_script
from demo.run_demo import dry_run, load_config


# ---------------------------------------------------------------------------
# SRT time formatting
# ---------------------------------------------------------------------------

def test_fmt_srt_zero():
    assert _fmt_srt_time(0) == "00:00:00,000"


def test_fmt_srt_seconds_and_ms():
    # 62.345 s → 00:01:02,345
    assert _fmt_srt_time(62.345) == "00:01:02,345"


def test_fmt_srt_hours():
    # 3661.5 s = 1h 1m 1s 500ms
    assert _fmt_srt_time(3661.5) == "01:01:01,500"


def test_fmt_srt_negative_clamps_to_zero():
    assert _fmt_srt_time(-1.0) == "00:00:00,000"


def test_fmt_srt_rounds_correctly():
    # 0.0004 s → 000 ms; 0.0006 → 001
    assert _fmt_srt_time(0.0004) == "00:00:00,000"
    assert _fmt_srt_time(0.0006) == "00:00:00,001"


# ---------------------------------------------------------------------------
# Narrator lifecycle
# ---------------------------------------------------------------------------

def test_narrator_accumulates_time(tmp_path: Path):
    n = Narrator(tmp_path / "subs.srt", tmp_path / "manifest.json", "http://x")
    n.begin_step("a", "wait", "hello", 2.0)
    n.begin_step("b", "navigate", "world", 3.5)
    assert n.total_duration_s == pytest.approx(5.5)


def test_narrator_writes_valid_srt(tmp_path: Path):
    n = Narrator(tmp_path / "subs.srt", tmp_path / "manifest.json", "http://x")
    n.begin_step("intro", "caption", "hello there", 2.0)
    n.begin_step("second", "navigate", "second beat", 3.0)
    n.finalize()
    content = (tmp_path / "subs.srt").read_text(encoding="utf-8")
    # Two entries, one blank line separating each
    assert "1\n00:00:00,000 --> 00:00:02,000\nhello there" in content
    assert "2\n00:00:02,000 --> 00:00:05,000\nsecond beat" in content


def test_narrator_srt_skips_empty_narration(tmp_path: Path):
    n = Narrator(tmp_path / "subs.srt", tmp_path / "manifest.json", "http://x")
    n.begin_step("intro", "wait", "", 2.0)                # no caption
    n.begin_step("visible", "caption", "on-screen", 3.0)
    n.finalize()
    content = (tmp_path / "subs.srt").read_text(encoding="utf-8")
    # SRT should renumber to 1 for the visible step? No — the current
    # implementation keeps the original idx to keep manifest ↔ srt aligned.
    assert "on-screen" in content
    # Empty narration should not appear as a blank subtitle body.
    assert "\n\n\n" not in content


def test_manifest_is_valid_json(tmp_path: Path):
    n = Narrator(tmp_path / "s.srt", tmp_path / "m.json", "http://x", "test-story")
    n.begin_step("a", "wait", "hi", 1.0)
    n.finalize()
    data = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
    assert data["storyboard_name"] == "test-story"
    assert data["base_url"] == "http://x"
    assert data["total_duration_s"] == 1.0
    assert len(data["steps"]) == 1
    assert data["steps"][0]["narration"] == "hi"


# ---------------------------------------------------------------------------
# Overlay JS
# ---------------------------------------------------------------------------

def test_overlay_script_contains_updater():
    js = build_overlay_script({
        "position": "bottom",
        "max_width_pct": 65,
        "background": "rgba(0, 0, 0, 0.8)",
        "color": "#FFFFFF",
        "border_radius_px": 10,
        "padding": "16px 24px",
        "font_family": "Arial",
    })
    assert "__aurumSetCaption" in js
    assert "__aurum_demo_overlay__" in js
    assert "rgba(0, 0, 0, 0.8)" in js


def test_overlay_uses_top_position_when_configured():
    js_top = build_overlay_script({"position": "top"})
    js_bot = build_overlay_script({"position": "bottom"})
    # Ensure the CSS property is set on the right axis (top vs bottom key).
    assert '"top": "48px"' in js_top
    assert '"bottom": "48px"' in js_bot


# ---------------------------------------------------------------------------
# Config + dry-run
# ---------------------------------------------------------------------------

def test_default_config_loads_and_has_storyboard():
    cfg_path = Path(__file__).resolve().parents[1] / "demo" / "config.yaml"
    cfg = load_config(cfg_path)
    assert cfg["site"]["base_url"].startswith("https://")
    assert isinstance(cfg["storyboard"], list) and len(cfg["storyboard"]) >= 8
    for step in cfg["storyboard"]:
        assert "action" in step and "name" in step and "duration_s" in step


def test_default_storyboard_total_duration_is_reasonable():
    """Spec says ~60s — accept 40–90s window."""
    cfg_path = Path(__file__).resolve().parents[1] / "demo" / "config.yaml"
    cfg = load_config(cfg_path)
    total = sum(float(s.get("duration_s", 0)) for s in cfg["storyboard"])
    assert 40 <= total <= 90, f"storyboard total {total}s not close to 60s"


def test_dry_run_prints_and_returns_zero(capsys):
    cfg_path = Path(__file__).resolve().parents[1] / "demo" / "config.yaml"
    cfg = load_config(cfg_path)
    rc = dry_run(cfg)
    out = capsys.readouterr().out
    assert rc == 0
    assert "AURUM demo" in out
    assert "Total scripted duration" in out
