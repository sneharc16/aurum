"""AURUM live-site demo recorder (Phase 8, spec §12.9).

Drives Playwright/Chromium against the deployed AURUM site to produce:
  * an MP4 recording of the full 60-second walkthrough,
  * per-step PNG screenshots (deck-ready),
  * an `.srt` subtitles file for post-production voice-over,
  * a `demo_manifest.json` mapping each frame's timestamp to its narration.

The storyboard is data — see ``demo/config.yaml``. Edit that to tweak
timing, captions, or the on-site clicks; nothing in Python needs changing.
"""
from __future__ import annotations

__version__ = "0.8.0"
