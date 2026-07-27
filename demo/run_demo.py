"""End-to-end live-site demo runner.

Usage:
    # Real recording — needs Chromium installed via `playwright install chromium`
    python -m demo.run_demo --config demo/config.yaml

    # Sanity-check the storyboard without a browser
    python -m demo.run_demo --config demo/config.yaml --dry-run

    # Override the base URL (e.g. local dev server)
    python -m demo.run_demo --base-url http://localhost:5173

The command produces (under output.video_dir / output.screenshot_dir):
    * aurum_demo.webm   — Playwright's raw video (Chromium)
    * aurum_demo.mp4    — if ffmpeg is on PATH, we convert automatically
    * step_XX_<name>.png — per-beat screenshots
    * aurum_demo.srt    — timed subtitles
    * demo_manifest.json — machine-readable step-by-step trace
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from .actions import ACTION_MAP
from .narrator import Narrator
from .overlay import install_overlay, set_caption

log = logging.getLogger("aurum.demo")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def apply_cli_overrides(cfg: dict[str, Any], args: argparse.Namespace) -> None:
    if args.base_url:
        cfg["site"]["base_url"] = args.base_url
    if args.member_id:
        cfg["site"]["showcase_member_id"] = args.member_id


# ---------------------------------------------------------------------------
# Dry-run: prints storyboard without launching a browser
# ---------------------------------------------------------------------------

def dry_run(cfg: dict[str, Any]) -> int:
    print("═" * 72)
    print(f"AURUM demo — dry-run against {cfg['site']['base_url']}")
    print("═" * 72)
    total = 0.0
    for i, step in enumerate(cfg["storyboard"], start=1):
        dur = float(step.get("duration_s", 3))
        total += dur
        arrow = f"[{i:02d}] +{dur:>4.1f}s  {step['action']:<10s}"
        args = step.get("args", {})
        detail = ""
        if step["action"] == "navigate":
            detail = f"→ {args.get('path', '/')}"
        elif step["action"] in ("scroll_to", "hover", "click"):
            detail = f"→ {args.get('text', [])!r}"
        print(f"{arrow}  {step['name']:<24s} {detail}")
        for ln in (step.get("narration") or "").strip().splitlines():
            print(f"          │ {ln}")
        print()
    print(f"Total scripted duration: {total:.1f}s")
    return 0


# ---------------------------------------------------------------------------
# Live runner
# ---------------------------------------------------------------------------

async def _run_live(cfg: dict[str, Any], out_dirs: dict[str, Path]) -> None:
    from playwright.async_api import async_playwright                   # runtime import

    site = cfg["site"]
    overlay_cfg = cfg["overlay"]
    output = cfg["output"]

    narrator = Narrator(
        subtitle_path=Path(output["subtitle_path"]),
        manifest_path=Path(output["manifest_path"]),
        base_url=site["base_url"],
    )

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--disable-dev-shm-usage",
                "--no-sandbox",
                # Consistent, deterministic frame timing:
                "--force-color-profile=srgb",
            ],
        )
        context = await browser.new_context(
            viewport=site["viewport"],
            record_video_dir=str(out_dirs["video"]),
            record_video_size=output.get("video_size", site["viewport"]),
            device_scale_factor=1,
        )
        page = await context.new_page()

        # Load a blank page first so we can install the overlay before the
        # first real navigate — the overlay must persist across page loads.
        await page.goto("about:blank")
        await install_overlay(page, overlay_cfg)
        await set_caption(page, "")

        # Re-install overlay after every navigation (SPA route changes
        # usually preserve the DOM, but full loads clear it).
        page.on("load", lambda _: asyncio.create_task(_reinstall(page, overlay_cfg)))

        for i, step in enumerate(cfg["storyboard"], start=1):
            action = step["action"]
            args = step.get("args", {}) or {}
            duration_s = float(step.get("duration_s", 3))
            narration = (step.get("narration") or "").strip()

            log.info("[step %02d] %-10s %s (%.1fs)", i, action, step["name"], duration_s)
            rec = narrator.begin_step(step["name"], action, narration, duration_s)

            fn = ACTION_MAP.get(action)
            if fn is None:
                log.warning("unknown action %r — skipping", action)
                continue

            # Captions apply *before* the beat's action runs so overlays
            # cross-fade cleanly on top of hovers/scrolls.
            await set_caption(page, narration)

            try:
                result = await fn(page, args, site)
                if action == "screenshot" and result:
                    rec.screenshot = result
            except Exception as e:                                       # noqa: BLE001
                log.warning("step %02d failed: %s — continuing", i, e)
                rec.detail["error"] = str(e)[:200]

            # Auto-screenshot each beat for the deck (unless the storyboard
            # already did an explicit screenshot).
            if action != "screenshot":
                shot = out_dirs["screenshots"] / f"step_{i:02d}_{step['name']}.png"
                try:
                    await page.screenshot(path=str(shot))
                    rec.screenshot = str(shot)
                except Exception as e:                                   # noqa: BLE001
                    log.warning("auto-screenshot failed: %s", e)

            # Hold this beat on screen for the scripted duration.
            await page.wait_for_timeout(int(duration_s * 1000))

        # Clear caption before closing so the trailing frames aren't muddled.
        await set_caption(page, "")
        await page.wait_for_timeout(400)
        await context.close()
        await browser.close()

    # Locate the produced .webm and finalize outputs.
    webms = sorted(out_dirs["video"].glob("*.webm"))
    video_path = webms[-1] if webms else None
    narrator.finalize(video_path)

    if video_path is not None:
        renamed = out_dirs["video"] / "aurum_demo.webm"
        if renamed.exists():
            renamed.unlink()
        video_path.rename(renamed)
        video_path = renamed
        _maybe_convert_to_mp4(video_path)


async def _reinstall(page, overlay_cfg: dict[str, Any]) -> None:
    try:
        await install_overlay(page, overlay_cfg)
    except Exception as e:                                              # noqa: BLE001
        log.debug("overlay reinstall skipped: %s", e)


def _maybe_convert_to_mp4(webm_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        log.info("ffmpeg not on PATH — leaving %s as-is (no MP4 conversion)", webm_path.name)
        return
    mp4_path = webm_path.with_suffix(".mp4")
    log.info("converting %s → %s via ffmpeg", webm_path.name, mp4_path.name)
    try:
        subprocess.run(
            [ffmpeg, "-y", "-i", str(webm_path), "-c:v", "libx264",
             "-preset", "medium", "-crf", "20", "-movflags", "+faststart",
             "-loglevel", "error", str(mp4_path)],
            check=True,
        )
    except (subprocess.CalledProcessError, OSError) as e:
        log.warning("ffmpeg conversion failed: %s", e)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.yaml")))
    ap.add_argument("--base-url", default=None, help="override site.base_url")
    ap.add_argument("--member-id", default=None, help="override site.showcase_member_id")
    ap.add_argument("--dry-run", action="store_true", help="print storyboard, don't launch browser")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s %(message)s",
    )

    cfg = load_config(args.config)
    apply_cli_overrides(cfg, args)

    if args.dry_run:
        return dry_run(cfg)

    out_dirs = {
        "video": Path(cfg["output"]["video_dir"]),
        "screenshots": Path(cfg["output"]["screenshot_dir"]),
    }
    for d in out_dirs.values():
        d.mkdir(parents=True, exist_ok=True)

    try:
        asyncio.run(_run_live(cfg, out_dirs))
    except ImportError as e:
        print(
            "\nERROR: playwright not installed.\n"
            "Fix:  python -m pip install 'playwright>=1.44' && python -m playwright install chromium\n",
            file=sys.stderr,
        )
        return 2

    print("\n✅ demo produced:")
    print(f"   {cfg['output']['video_dir']}/aurum_demo.webm  (or .mp4 if ffmpeg was on PATH)")
    print(f"   {cfg['output']['screenshot_dir']}/step_*.png")
    print(f"   {cfg['output']['subtitle_path']}")
    print(f"   {cfg['output']['manifest_path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
