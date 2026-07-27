#!/usr/bin/env bash
# Deploy the AURUM API to Cloud Run from your laptop.
#
# Prerequisites (one-time, per project):
#   1. Install gcloud:  https://cloud.google.com/sdk/docs/install
#   2. Authenticate:    gcloud auth login  &&  gcloud auth application-default login
#   3. Set project:     gcloud config set project YOUR_PROJECT_ID
#   4. Enable APIs:     gcloud services enable run.googleapis.com \
#                                              artifactregistry.googleapis.com \
#                                              cloudbuild.googleapis.com \
#                                              bigquery.googleapis.com
#   5. Create AR repo:  gcloud artifacts repositories create aurum \
#                          --repository-format=docker \
#                          --location=us-central1
#
# Then to deploy:
#   bash deploy/api/deploy.sh
#
# Env overrides (all optional):
#   REGION=us-central1  SERVICE_NAME=aurum-api  MIN_INSTANCES=0

set -euo pipefail

REGION="${REGION:-us-central1}"
AR_REPO="${AR_REPO:-aurum}"
SERVICE_NAME="${SERVICE_NAME:-aurum-api}"
MIN_INSTANCES="${MIN_INSTANCES:-0}"
MAX_INSTANCES="${MAX_INSTANCES:-5}"
MEMORY="${MEMORY:-2Gi}"
CPU="${CPU:-1}"
CONCURRENCY="${CONCURRENCY:-40}"
ALLOW_UNAUTH="${ALLOW_UNAUTH:-true}"

PROJECT_ID="$(gcloud config get-value project 2>/dev/null || true)"
if [ -z "${PROJECT_ID}" ]; then
  echo "ERROR: gcloud project not set. Run: gcloud config set project YOUR_PROJECT_ID" >&2
  exit 1
fi

COMMIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo local-$(date +%s))"
IMAGE_TAG="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/${SERVICE_NAME}:${COMMIT_SHA}"

echo "════════════════════════════════════════════════════════════════════"
echo "  Deploying AURUM API to Cloud Run"
echo "  Project:      ${PROJECT_ID}"
echo "  Region:       ${REGION}"
echo "  Service:      ${SERVICE_NAME}"
echo "  Image tag:    ${COMMIT_SHA}"
echo "  Scale:        ${MIN_INSTANCES} → ${MAX_INSTANCES} instances"
echo "════════════════════════════════════════════════════════════════════"

# --- 1. Submit to Cloud Build (builds + pushes + deploys in GCP) --------
# Cheaper than Docker-building locally if you have a big image.
if [ "${1:-}" = "--local-docker" ]; then
  echo "→ Building locally (docker buildx)..."
  docker build --platform=linux/amd64 -t "${IMAGE_TAG}" -f Dockerfile .
  gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet
  docker push "${IMAGE_TAG}"

  echo "→ Deploying to Cloud Run..."
  gcloud run deploy "${SERVICE_NAME}" \
    --image="${IMAGE_TAG}" \
    --region="${REGION}" \
    --platform=managed \
    --min-instances="${MIN_INSTANCES}" \
    --max-instances="${MAX_INSTANCES}" \
    --memory="${MEMORY}" \
    --cpu="${CPU}" \
    --concurrency="${CONCURRENCY}" \
    --port=8080 \
    --timeout=60s \
    --set-env-vars="ENV=production,BQ_PROJECT_ID=${PROJECT_ID}" \
    $( [ "${ALLOW_UNAUTH}" = "true" ] && echo "--allow-unauthenticated" || echo "--no-allow-unauthenticated" )
else
  echo "→ Submitting to Cloud Build (build + push + deploy in one shot)..."
  gcloud builds submit \
    --config=deploy/api/cloudbuild.yaml \
    --substitutions="_REGION=${REGION},_AR_REPO=${AR_REPO},_SERVICE_NAME=${SERVICE_NAME},_MIN_INSTANCES=${MIN_INSTANCES},_MAX_INSTANCES=${MAX_INSTANCES},_MEMORY=${MEMORY},_CPU=${CPU},_CONCURRENCY=${CONCURRENCY},_ALLOW_UNAUTH=${ALLOW_UNAUTH},_IMAGE_TAG=${COMMIT_SHA}"
fi

URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${REGION}" --format='value(status.url)')"

echo ""
echo "════════════════════════════════════════════════════════════════════"
echo "✅ Deployed."
echo "   URL:       ${URL}"
echo "   OpenAPI:   ${URL}/docs"
echo "   Health:    curl -fsS ${URL}/docs"
echo "════════════════════════════════════════════════════════════════════"
