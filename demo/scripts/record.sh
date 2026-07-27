#!/usr/bin/env bash
# Record the AURUM 60-second walkthrough against the deployed site.
#
#   bash demo/scripts/record.sh                    # → default config
#   bash demo/scripts/record.sh --base-url URL     # → override target
#   bash demo/scripts/record.sh --dry-run          # → print storyboard only

set -euo pipefail
cd "$(dirname "$0")/../.."

python -m demo.run_demo "$@"

echo
echo "Outputs:"
echo "  reports/demo/video/aurum_demo.webm  (or .mp4 if ffmpeg present)"
echo "  reports/demo/screenshots/step_*.png"
echo "  reports/demo/aurum_demo.srt"
echo "  reports/demo/demo_manifest.json"
