# AURUM · Deployment Guide

This document walks you from a fresh clone to a live, publicly-accessible
production stack:

- **Web app** → Vercel (React/Vite build)
- **API** → Cloud Run (containerized FastAPI on GCP)
- **Warehouse** → BigQuery (already the spec's default)

Total elapsed time on a first deploy: **~30–45 minutes**, most of it
Cloud provider account setup you only ever do once.

## Table of contents

1. [Prerequisites](#prerequisites)
2. [Deploy the API to Cloud Run](#deploy-the-api-to-cloud-run)
3. [Deploy the web app to Vercel](#deploy-the-web-app-to-vercel)
4. [Wire them together](#wire-them-together)
5. [Enable auto-deploy via GitHub Actions](#enable-auto-deploy-via-github-actions)
6. [Alternative: Render for both services](#alternative-render-for-both-services)
7. [Environment variables reference](#environment-variables-reference)
8. [Troubleshooting](#troubleshooting)

---

## Prerequisites

Install these once on your local machine:

| Tool | What it does | Install |
| --- | --- | --- |
| `git`, `python 3.11`, `node 22` | Repo + build | You already have these |
| `gcloud` CLI | GCP deploys | https://cloud.google.com/sdk/docs/install |
| `docker` (optional) | Local container builds | https://www.docker.com |
| `vercel` CLI | Web deploys | `npm i -g vercel` |

You also need:

- **A GCP account** with billing enabled. New accounts get $300 free credit.
  Cloud Run's free tier covers ~2M requests/month.
- **A Vercel account.** Free-tier is fine for the hackathon and personal
  demos.
- **A GitHub account** — you have this already (`sneharc16`).

---

## Deploy the API to Cloud Run

### 1. Create the GCP project (skip if you have one)

```bash
gcloud projects create aurum-prod --name="AURUM Production"
gcloud config set project aurum-prod
gcloud alpha billing accounts list                       # find your billing acct ID
gcloud beta billing projects link aurum-prod \
  --billing-account=BILLING_ACCT_ID
```

### 2. Enable the APIs Cloud Run needs

```bash
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  iamcredentials.googleapis.com \
  bigquery.googleapis.com
```

### 3. Create the Artifact Registry repo

```bash
gcloud artifacts repositories create aurum \
  --repository-format=docker \
  --location=us-central1 \
  --description="AURUM container images"
```

### 4. Deploy

```bash
bash deploy/api/deploy.sh
```

That script (a) submits a Cloud Build job (build image → push to Artifact
Registry → deploy to Cloud Run), (b) waits for the service to come up,
(c) prints the live URL.

Expected output:

```
✅ Deployed.
   URL:     https://aurum-api-abc123-uc.a.run.app
   OpenAPI: https://aurum-api-abc123-uc.a.run.app/docs
```

**Try it:**

```bash
curl https://aurum-api-abc123-uc.a.run.app/docs        # → HTML swagger UI
curl https://aurum-api-abc123-uc.a.run.app/v1/portfolio/breakage
```

### 5. (Optional) Wire up BigQuery for real data

By default the container runs the API in *synthetic repository mode* — no
credentials needed. For real BigQuery data:

```bash
# Create a service account and grant it BigQuery access.
gcloud iam service-accounts create aurum-api-runtime \
  --display-name="AURUM API Cloud Run identity"

gcloud projects add-iam-policy-binding aurum-prod \
  --member="serviceAccount:aurum-api-runtime@aurum-prod.iam.gserviceaccount.com" \
  --role="roles/bigquery.dataViewer"

gcloud projects add-iam-policy-binding aurum-prod \
  --member="serviceAccount:aurum-api-runtime@aurum-prod.iam.gserviceaccount.com" \
  --role="roles/bigquery.jobUser"

# Redeploy Cloud Run using that identity.
gcloud run services update aurum-api \
  --region=us-central1 \
  --service-account="aurum-api-runtime@aurum-prod.iam.gserviceaccount.com" \
  --set-env-vars="AURUM_REPOSITORY_MODE=bigquery,BQ_DATASET=aurum"
```

---

## Deploy the web app to Vercel

### 1. One-time project link

```bash
cd web
vercel login                    # opens browser
vercel link                     # creates .vercel/project.json (add to .gitignore)
```

### 2. Set the API URL

```bash
vercel env add AURUM_API_BASE_URL production
# When prompted, paste the Cloud Run URL from the API deploy step.
```

Also add it for `preview` and `development` environments if you want the
preview URLs to hit the same API.

### 3. Deploy

```bash
bash deploy/web/deploy.sh --prod
```

Vercel builds your Vite app in their runner and gives you a URL like
`https://aurum-web-sneharc16.vercel.app`. That's your production URL.
Every subsequent `git push` to main will auto-redeploy (see
[GitHub Actions](#enable-auto-deploy-via-github-actions) below).

### 4. (Optional) Custom domain

In the Vercel dashboard → your project → Settings → Domains → add
`aurum.yourdomain.com`. Vercel provisions the TLS cert automatically.

---

## Wire them together

Just one thing needs to happen: **the web app knows the API URL.** Set
`AURUM_API_BASE_URL` in Vercel (or Render, or wherever the web service
runs) to the API's URL. `web/lib/api-client.ts` reads it via
`process.env.AURUM_API_BASE_URL` inside the React Server Components that
render `/` and `/console` (`web/app/page.tsx`, `web/app/console/page.tsx`)
-- the fetch happens server-side, at request time, before any HTML reaches
the browser.

Because that fetch is server-to-server, **CORS does not need to be
configured for it** -- CORS only governs browser-initiated cross-origin
requests, and the browser never talks to the API directly in this path.
`api/app.py`'s `AURUM_CORS_ORIGINS` setting only matters if you later add
client-side calls to the API (e.g. wiring the "Use it" or "Preview"
buttons to real write endpoints).

If `AURUM_API_BASE_URL` is unset, or the API is unreachable when a page
renders, the frontend falls back to the built-in synthetic demo data
(`web/lib/demo-data.ts`, `web/lib/console-data.ts`) and shows a small
"Live API unreachable" note rather than failing.

---

## Enable auto-deploy via GitHub Actions

Both `deploy-api.yml` and `deploy-web.yml` workflows are included but
skip themselves if the required secrets aren't configured. Set them once
and every push to main deploys.

### GCP (Cloud Run auto-deploy)

Use **Workload Identity Federation** — no long-lived JSON keys leave GCP.

```bash
# 1. Create the workload identity pool + provider.
gcloud iam workload-identity-pools create github-pool \
  --location=global \
  --display-name="GitHub Actions pool"

gcloud iam workload-identity-pools providers create-oidc github-provider \
  --location=global \
  --workload-identity-pool=github-pool \
  --display-name="GitHub Actions" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository=='sneharc16/aurum'" \
  --issuer-uri=https://token.actions.githubusercontent.com

# 2. Create the deployer service account.
gcloud iam service-accounts create aurum-deployer \
  --display-name="AURUM GH Actions deployer"

# 3. Give it the deploy roles it needs.
PROJECT_ID=$(gcloud config get-value project)
for role in \
    roles/run.admin \
    roles/artifactregistry.writer \
    roles/iam.serviceAccountUser \
    roles/cloudbuild.builds.editor \
    roles/logging.viewer ; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:aurum-deployer@${PROJECT_ID}.iam.gserviceaccount.com" \
    --role="${role}"
done

# 4. Allow the GitHub OIDC identity to impersonate the deployer SA.
PROJECT_NUM=$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')
gcloud iam service-accounts add-iam-policy-binding \
  "aurum-deployer@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUM}/locations/global/workloadIdentityPools/github-pool/attribute.repository/sneharc16/aurum"
```

Then add these **GitHub repo secrets** (Settings → Secrets → Actions):

| Secret name | Value |
| --- | --- |
| `GCP_PROJECT_ID` | `aurum-prod` (your project id) |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | `projects/PROJECT_NUM/locations/global/workloadIdentityPools/github-pool/providers/github-provider` |
| `GCP_SERVICE_ACCOUNT` | `aurum-deployer@aurum-prod.iam.gserviceaccount.com` |

Push anything to main → deploy-api.yml fires → your Cloud Run service
updates in ~5 minutes.

### Vercel (auto-deploy)

Simpler. Vercel has native GitHub integration but this repo's workflow
uses their CLI for tighter control.

1. Get a token: https://vercel.com/account/tokens → **Create Token**.
2. Read `web/.vercel/project.json` — it has `orgId` and `projectId`.
3. Add three **GitHub repo secrets**:

| Secret | Value |
| --- | --- |
| `VERCEL_TOKEN` | The token from step 1 |
| `VERCEL_ORG_ID` | `orgId` from project.json |
| `VERCEL_PROJECT_ID` | `projectId` from project.json |

Push to main → deploy-web.yml fires → Vercel URL updates in ~2 minutes.

---

## Alternative: Render for both services

If GCP/Vercel setup is more than you want to do right now, `render.yaml`
at the repo root deploys **both** the API and the web app from a single
Blueprint — no service accounts, no Artifact Registry, no Vercel account.

1. `render.yaml` is already on `main`.
2. Go to https://dashboard.render.com → **New** → **Blueprint** →
   connect your GitHub → pick `sneharc16/aurum` → **Apply**.
3. Render creates two services in one pass:
   - `aurum-api` — builds from `Dockerfile`, same as the Cloud Run path.
   - `aurum-web` — builds with `npm ci && npx vinext build` (bypassing
     `scripts/build-verified.sh`, which assumes GNU `timeout` and packages
     an OpenAI-Sites-specific hosting manifest that doesn't apply here),
     and serves with `npm run start` (`vinext start`, which honors Render's
     `PORT` env var natively).
4. Each service gets its own `https://<name>-<hash>.onrender.com` URL,
   visible in the dashboard once the build finishes.

The Cloud Run+Vercel path and the Render path are **not mutually
exclusive** — you can run both. The web app fetches from the API
server-side (see [Wire them together](#wire-them-together)) whenever
`AURUM_API_BASE_URL` is set — set it on `aurum-web` to the `aurum-api`
service's URL from the Render dashboard once `aurum-api` is up. Until
then, or if the API becomes unreachable, `aurum-web` falls back to its
built-in synthetic demo data automatically.

Trade-off: Render's free tier (used here for `aurum-web`) sleeps after
15 min idle (first request takes ~30s to wake). `aurum-api` is on the
`starter` plan since xgboost needs more memory than the free tier gives.
Cloud Run's scale-to-zero is faster (~2s cold start). For a hackathon
demo, either is fine.

---

## Environment variables reference

### API (Cloud Run)

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `PORT` | auto (Cloud Run) | `8080` | Where uvicorn binds |
| `HOST` | no | `0.0.0.0` | Bind address |
| `ENV` | no | `development` | `production` in Cloud Run |
| `WEB_CONCURRENCY` | no | `2` | Number of uvicorn workers |
| `AURUM_REPOSITORY_MODE` | no | `synthetic` | `bigquery` for real data |
| `BQ_PROJECT_ID` | if `bigquery` | — | Your GCP project |
| `BQ_DATASET` | if `bigquery` | `aurum` | Dataset name |
| `LOG_LEVEL` | no | `INFO` | `DEBUG` for troubleshooting |

### Web (Vercel, Render, or any Node host)

| Variable | Required | Purpose |
| --- | --- | --- |
| `AURUM_API_BASE_URL` | no | Full API origin, no trailing slash. Server-side only (read via `process.env`, never sent to the browser). Unset → renders synthetic demo data instead of calling the API. |

---

## Troubleshooting

### API build fails on `pip install xgboost`

Likely out-of-memory in Cloud Build's default machine. The
`cloudbuild.yaml` already uses `E2_HIGHCPU_8` which has enough. If you
edited to a smaller type, bump it back.

### Web app shows demo data instead of live numbers

This is either intentional (no `AURUM_API_BASE_URL` configured, so it's
using the built-in fallback on purpose) or the fetch failed — check for
the "Live API unreachable" note on the page. If present: confirm
`AURUM_API_BASE_URL` is set for the environment you're deploying to
(`vercel env ls`, or the Render dashboard's env var list), and that it's
reachable from the web service (try `curl <that URL>/healthz` from
somewhere with equivalent network access).

### CORS error in browser console

This should not come up for the default page loads (`/`, `/console`) —
they fetch server-side, which isn't subject to CORS. If you've added a
*client-side* call to the API (e.g. wiring a button to a live POST
endpoint), update `AURUM_CORS_ORIGINS` in the API's environment to
include your web app's origin, and redeploy the API. Wildcards work but
are a security anti-pattern — list your domains explicitly.

### Cold start too slow

Cloud Run: set `--min-instances=1` in `cloudbuild.yaml` (costs ~$5/mo)
so at least one instance stays warm.

### API 500s only in production, works locally

Check Cloud Run logs:
```bash
gcloud run services logs read aurum-api --region=us-central1 --limit=100
```

The most common cause is missing serving-doc parquet files that were on
your laptop but not baked into the image. Either commit them under
`data/` (small demos only) or flip to `AURUM_REPOSITORY_MODE=bigquery`.
