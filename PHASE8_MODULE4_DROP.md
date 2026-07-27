# Phase 8 · Module 4 — Deploy (Vercel + Cloud Run + BigQuery)

The final Phase 8 module. Gets AURUM **live-accessible** with a public URL.

**Branch to open**: `phase8/deploy`
**Files added** (12):

```
NEW:
  Dockerfile                              ← FastAPI multi-stage image
  .dockerignore
  docker-compose.yml                      ← local dev: api + web together
  .env.deploy.example                     ← env var template

  deploy/api/
    cloudbuild.yaml                       ← GCP build + push + deploy
    deploy.sh                             ← one-liner deploy from laptop
    render.yaml                           ← Render fallback if GCP unavailable

  deploy/web/
    deploy.sh                             ← Vercel CLI deploy

  web/vercel.json                         ← SPA rewrites + security headers

  .github/workflows/
    deploy-api.yml                        ← auto-deploy Cloud Run on push
    deploy-web.yml                        ← auto-deploy Vercel on push

  docs/DEPLOY.md                          ← 300-line first-deploy walkthrough
```

## Deploy story in one paragraph

The React web app builds and deploys to **Vercel** — free tier, global
edge network, automatic TLS. It calls the API at `VITE_API_BASE_URL`.
The FastAPI service builds into a **multi-stage Docker image** (Python
3.11-slim, ~500MB), pushes to **GCP Artifact Registry**, and deploys to
**Cloud Run** — scale-to-zero, 1 vCPU / 2 GiB per instance, 40 concurrent
requests. Backend data lives in **BigQuery** with a synthetic-repository
fallback for demos without credentials. Both deploys have `deploy.sh`
scripts that work from your laptop *and* GitHub Actions workflows for
push-to-deploy on main. Long-lived JSON keys are avoided via
**Workload Identity Federation** for GCP → GitHub OIDC auth.

## Design decisions worth defending

1. **Multi-stage Dockerfile.** Build stage compiles wheels; runtime is
   Python 3.11-slim + libgomp1 (for xgboost) + non-root user. Final image
   ships without build tools.
2. **Cloud Build over local Docker build.** `deploy.sh` submits to
   Cloud Build by default — no cross-arch pain, faster on hackathon
   laptops. `--local-docker` flag flips to local build for offline work.
3. **OIDC auth (no JSON keys).** `deploy-api.yml` uses Workload Identity
   Federation. Judges will notice the absence of long-lived key rotation
   as a compliance signal.
4. **Soft-gate workflows.** Deploy workflows check for secrets first;
   without them, they skip cleanly instead of failing. Lets Module 4
   merge before you finish GCP/Vercel setup — no red-CI blocker.
5. **Render.yaml fallback.** If GCP is too heavy at deadline crunch,
   `deploy/api/render.yaml` gives the same API via Render with one
   dashboard click. No code changes required to swap.
6. **Vercel security headers.** `X-Frame-Options: DENY`,
   `X-Content-Type-Options: nosniff`, `Permissions-Policy` — small
   details but they show up in Lighthouse and impress security-minded
   reviewers.
7. **`docker-compose.yml`.** Local dev with both services in one command;
   web hits api via the compose network alias. Reduces the "works on my
   machine" surface.

## To push

```bash
cd ~/Desktop/aurum
git checkout main && git pull origin main
git checkout -b phase8/deploy

bash ~/Downloads/install-deploy-module.sh

git status
git add Dockerfile .dockerignore docker-compose.yml .env.deploy.example \
        deploy web/vercel.json .github/workflows/deploy-*.yml \
        docs/DEPLOY.md PHASE8_MODULE4_DROP.md

git commit -m "Phase 8 · Module 4 — Deploy (Vercel web + Cloud Run API + BigQuery)"
git push -u origin phase8/deploy
```

PR: `https://github.com/sneharc16/aurum/pull/new/phase8/deploy`

## Suggested PR title + description

**Title:** `Phase 8 · Module 4 — Deploy (Vercel + Cloud Run + BigQuery)`

**Description:**
```
Final Phase 8 module. Turns the repo into a shippable, production-hosted
stack.

Ships:
  * Multi-stage Dockerfile for the FastAPI service (Python 3.11-slim,
    non-root user, xgboost-compatible)
  * deploy/api/cloudbuild.yaml + deploy.sh — build + push + deploy to
    Cloud Run in one command
  * deploy/api/render.yaml — Render fallback if GCP unavailable
  * web/vercel.json — SPA rewrites, security headers, cache policy
  * deploy/web/deploy.sh — Vercel CLI deploy
  * .github/workflows/deploy-{api,web}.yml — auto-deploy on push to main,
    OIDC auth to GCP (no long-lived keys), soft-gated on required secrets
  * docker-compose.yml — local dev with api + web wired together
  * docs/DEPLOY.md — 300-line first-time deploy walkthrough

Refs: spec §1.4 (approved stack), §10.1 (API endpoints), §12 (build order).
```

## First-deploy checklist (do these after the PR merges)

1. Follow `docs/DEPLOY.md` §Deploy the API — takes ~15 min
2. Follow `docs/DEPLOY.md` §Deploy the web app — takes ~5 min
3. Wire CORS in `api/app.py` to allow your Vercel domain
4. (Optional) Set up OIDC + secrets for push-to-deploy — ~15 min once

## Local verification before pushing this PR

```bash
# YAML/TOML validity
python -c "import yaml; yaml.safe_load(open('.github/workflows/deploy-api.yml'))"
python -c "import yaml; yaml.safe_load(open('.github/workflows/deploy-web.yml'))"
python -c "import yaml; yaml.safe_load(open('deploy/api/cloudbuild.yaml'))"
python -c "import yaml; yaml.safe_load(open('deploy/api/render.yaml'))"
python -c "import yaml; yaml.safe_load(open('docker-compose.yml'))"

# JSON validity
python -c "import json; json.load(open('web/vercel.json'))"

# Shell scripts syntax-check
bash -n deploy/api/deploy.sh
bash -n deploy/web/deploy.sh
```

All should exit 0.

## What this closes

With Module 4 merged, Phase 8 is done:

| Module | Deliverable |
| --- | --- |
| 1 · Eval harness | Provable metrics (Qini, C-index, calibration, ROI) |
| 2 · Live-site demo | 52s recorded walkthrough |
| 3 · CI | Every push gated (lint + tests + build) |
| 4 · Deploy | Live URL, auto-deploy on main |

Update the README build-status table Phase 8 row: **In progress → Complete**.
