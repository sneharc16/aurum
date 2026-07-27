# AURUM · Live-site Demo Recorder (`demo/`)

Phase 8's second deliverable. Drives a headless Chromium against the
deployed AURUM site to produce a **~52-second walkthrough recording** with
on-screen captions, per-beat screenshots, and SRT subtitles — the exact
artifact judges see.

## The story (spec §12.9)

One PLAT member — **Priya**, RVR 0.61, anniversary in 74 days — walked
end to end:

1. Value Meter → RVR ring → 3 unclaimed benefits ($283) → protection drawer
2. Console → M2 flags her in the red band → M3 says persuadable (τ̂ = +0.24)
3. Nudge sent (10% ghost holdout)
4. Ring animates from 0.61 → 0.72
5. ROI tile ticks: +$46k redemption CI, +$1.9M spend halo → $44k discount rev

## Install & run

```bash
# One-time
bash demo/scripts/install.sh          # → playwright + chromium (+ ffmpeg check)

# Record against the deployed site (uses demo/config.yaml)
bash demo/scripts/record.sh

# Sanity-check the storyboard without a browser
python -m demo.run_demo --dry-run

# Point at a local dev server instead
python -m demo.run_demo --base-url http://localhost:5173
```

## Outputs (under `reports/demo/`)

| Artifact | Purpose |
| --- | --- |
| `video/aurum_demo.webm` (or `.mp4` if ffmpeg present) | Ready-to-share recording |
| `screenshots/step_XX_<name>.png` | Deck-ready stills, one per beat |
| `aurum_demo.srt` | Timed subtitles — drop into Premiere/DaVinci |
| `demo_manifest.json` | Machine-readable step trace (idx, time, narration, screenshot path) |

## How it's built

* **Storyboard is data.** `demo/config.yaml` defines every navigate, scroll,
  hover, click, caption, and duration. Tune the demo without editing Python.
* **Selectors are text-content, not CSS.** Playwright's `get_by_text` is
  stable across React rebuilds — if you change a class name, the demo still
  runs.
* **Graceful failure.** If a selector doesn't match, the step logs a
  warning and continues. A one-shot recording never crashes because of a
  missing hover target.
* **On-screen captions via injected overlay** — a fixed-position `<div>`
  installed once per page load, updated in place between beats. Matches
  the §11.5.1 design tokens (deep navy at 92% opacity, Libre Franklin).
* **SRT + JSON manifest** produced from the same in-memory timing ledger
  the recorder uses, so subtitles and video are frame-accurate by
  construction.

## When you need to adjust

* **Captions read too fast or too slow?** Bump `duration_s` in
  `config.yaml`.
* **Selector doesn't grab the right element?** Edit the `text` list on the
  step; the first *visible* match wins. Multiple candidates are supported.
* **Different member for the walkthrough?** Change
  `site.showcase_member_id` (or pass `--member-id M12345`) — the story
  narration will still make sense; only the ring numbers differ.

## Requirements

* Python 3.11+
* `playwright>=1.44` + Chromium (installed by `install.sh`)
* Optional: `ffmpeg` on PATH for automatic `.webm → .mp4` conversion

## CI

`.github/workflows/demo.yml` runs the unit tests + `--dry-run` on every
push, verifying the storyboard total stays in the 40–90s window and the
config remains schema-valid. Full recording is a manual `workflow_dispatch`
so we don't hammer the deployed site on every commit.
