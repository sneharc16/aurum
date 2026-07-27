#!/usr/bin/env bash
# Deploy AURUM web to Vercel from your laptop.
#
# One-time setup:
#   1. npm i -g vercel
#   2. vercel login
#   3. From web/ folder: `vercel link`  (creates .vercel/project.json)
#   4. Set the API URL secret:
#          vercel env add VITE_API_BASE_URL production
#          # paste your Cloud Run URL (from deploy/api/deploy.sh output)
#
# Then to ship:
#   bash deploy/web/deploy.sh                  # → preview URL
#   bash deploy/web/deploy.sh --prod           # → production URL

set -euo pipefail

# Move into web/ regardless of where the script was invoked from.
cd "$(dirname "$0")/../../web"

FLAGS=""
if [ "${1:-}" = "--prod" ]; then
  FLAGS="--prod"
  echo "→ Deploying web to PRODUCTION..."
else
  echo "→ Deploying web preview..."
fi

command -v vercel >/dev/null 2>&1 || { echo "vercel CLI not installed: npm i -g vercel"; exit 1; }

vercel deploy $FLAGS --yes
