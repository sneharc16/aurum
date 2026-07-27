# Phase 8 · Module 2 — Live-site Demo Recorder

**Branch to open**: `phase8/demo-recorder`
**Files added** (10):

```
demo/
  __init__.py
  README.md
  config.yaml                     ← 13-beat storyboard (52s total)
  narrator.py                     ← SRT + manifest writer
  overlay.py                      ← on-screen caption <div> injector
  actions.py                      ← navigate/scroll/hover/click/screenshot
  run_demo.py                     ← Playwright driver + --dry-run
  scripts/
    install.sh                    ← one-time: playwright + chromium
    record.sh                     ← one-liner to record
tests/
  test_demo.py                    ← 14 tests, all green
.github/workflows/
  demo.yml                        ← CI: unit + dry-run every push;
                                    full recording on workflow_dispatch
```

## To push

```bash
cd path/to/aurum
git checkout main && git pull
git checkout -b phase8/demo-recorder

unzip -o ~/Downloads/aurum-phase8-demo.zip
# (extracts an aurum/ folder — mv its contents into your repo root if needed)

git add demo tests/test_demo.py .github/workflows/demo.yml PHASE8_MODULE2_DROP.md
git commit -m "Phase 8 · live-site demo recorder: 52s Priya walkthrough

- Playwright/Chromium driver against aurum-value.dxtx8yxfjr.chatgpt.site
- Storyboard is data (demo/config.yaml) — no Python edits to retune.
- Text-content selectors (Playwright get_by_text) — stable across
  React rebuilds; missing selectors log a warning, never crash.
- Injected in-page caption overlay matching §11.5.1 design tokens.
- Per-beat PNG screenshots + SRT subtitles + JSON manifest for
  post-production.
- Auto-convert .webm → .mp4 if ffmpeg on PATH.
- 14 unit tests, all green. CI runs unit + dry-run on every push;
  full live recording is manual workflow_dispatch."

git push -u origin phase8/demo-recorder
```

Then open PR: `https://github.com/sneharc16/aurum/compare/main...phase8/demo-recorder`

## Recording locally (what you'll actually run for the finale)

```bash
# One-time setup
bash demo/scripts/install.sh

# Record
bash demo/scripts/record.sh

# outputs under reports/demo/
ls reports/demo/
#   video/aurum_demo.mp4  (or .webm if no ffmpeg)
#   screenshots/step_01_title_card.png … step_13_close_card.png
#   aurum_demo.srt
#   demo_manifest.json
```

## Storyboard summary (52.0 s total)

| # | Beat | Duration | Narration hook |
| --- | --- | --- | --- |
| 01 | title_card | 3s | "AURUM — sixty seconds. One member. End to end." |
| 02 | open_value_meter | 2s | "Priya's Value Meter. Real card member view." |
| 03 | rvr_ring_focus | 4s | "RVR 0.61 — $546 of $895 fee — 74 days out" |
| 04 | unclaimed_top3 | 5s | "$283 on the table right now." |
| 05 | protection_drawer | 5s | "$418 of embedded protection." |
| 06 | open_console | 2s | "Same member — issuer view." |
| 07 | churn_risk_tile | 5s | "M2 flags her — top SHAP is RVR trajectory." |
| 08 | uplift_tile | 6s | "M3 says persuadable — τ̂ = +0.24." |
| 09 | money_burning | 4s | "$412k expected forfeiture this week." |
| 10 | nudge_send | 3s | "One nudge. 10% held out." |
| 11 | rvr_after_click | 5s | "Ring animates 0.61 → 0.72." |
| 12 | roi_tracker | 5s | "+$46k redemption CI, +$44k discount rev." |
| 13 | close_card | 3s | "Universal transparency. Provable outreach." |

Edit `demo/config.yaml` to add/remove/reorder beats — no code changes.

## Local verification before pushing

```bash
python -m pip install pyyaml pytest
python -m pytest tests/test_demo.py -v         # → 14 passed
python -m demo.run_demo --dry-run              # → prints the storyboard
```

## Known caveats

* **The exact `scroll_to` targets are text-based guesses.** If your
  deployed console labels a tile "Model M2 — Churn Hazard" instead of
  containing "Churn" and "risk", the selector will miss and the recorder
  will log a warning but keep going. First run: watch the log, adjust the
  `text:` lists in `config.yaml` to match your actual copy.
* **Fee/RVR numbers in the narration are illustrative.** For the finale
  recording either (a) seed the demo dataset so Priya's numbers match the
  narration verbatim, or (b) update the narration lines to reflect the
  actual serving-doc values for the showcase member.
