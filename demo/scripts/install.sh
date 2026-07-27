#!/usr/bin/env bash
# Install Playwright + Chromium for the AURUM demo recorder.
# Run once, then use `bash demo/scripts/record.sh`.

set -euo pipefail

echo "→ pip install playwright + pyyaml"
python -m pip install --upgrade "playwright>=1.44" pyyaml

echo "→ playwright install chromium"
python -m playwright install chromium

if command -v ffmpeg >/dev/null 2>&1; then
    echo "→ ffmpeg present: $(ffmpeg -version | head -n1)"
else
    echo "⚠  ffmpeg not on PATH — recording will produce .webm only (no .mp4)."
    echo "   macOS:      brew install ffmpeg"
    echo "   Debian/Ub:  sudo apt install ffmpeg"
    echo "   Windows:    winget install Gyan.FFmpeg"
fi

echo
echo "✅ demo dependencies installed."
echo "Next: bash demo/scripts/record.sh"
