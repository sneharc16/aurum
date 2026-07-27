# AURUM · FastAPI service — Cloud Run–ready container.
#
# Design goals:
#   * Python 3.11 (spec §1.4)
#   * Multi-stage: build wheels once, copy into a slim runtime image
#   * Runs as a non-root user (Cloud Run best practice, and needed
#     for some managed environments)
#   * Listens on $PORT (Cloud Run injects this; default 8080 locally)
#   * Boot-time serving docs live under /app/data (mount or bake in)
#
# Build:   docker build -t aurum-api .
# Run:     docker run -p 8080:8080 aurum-api

# ---- stage 1: builder ---------------------------------------------------
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build

# Minimal build deps for xgboost + pandas wheels on slim base.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency manifests first so Docker caches the pip install layer.
COPY pyproject.toml README.md ./
COPY .python-version ./.python-version

# Copy source (needed for editable install).
COPY api ./api
COPY warehouse ./warehouse
COPY actuarial ./actuarial
COPY ml ./ml
COPY nudge ./nudge
COPY eval ./eval

# Install with the [api] extra (pydantic, fastapi, uvicorn + BigQuery client).
# [ml] pulls in scikit-learn/xgboost for models loaded at request time.
RUN pip install --upgrade pip \
 && pip install -e ".[api,ml]" \
 || pip install "fastapi>=0.110" "pydantic>=2.5" "uvicorn[standard]>=0.27" \
                "pandas>=2.0" "numpy<3" scikit-learn xgboost \
                "google-cloud-bigquery>=3.20" pyyaml

# ---- stage 2: runtime ---------------------------------------------------
FROM python:3.11-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    HOST=0.0.0.0 \
    # gunicorn/uvicorn worker tuning (safe defaults for Cloud Run 1 vCPU)
    WEB_CONCURRENCY=2 \
    UVICORN_ACCESS_LOG=1

# libgomp1 needed at runtime for xgboost.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Non-root user for defense-in-depth. Cloud Run doesn't strictly require this
# but it's the recommended pattern.
RUN useradd --create-home --uid 1000 aurum
WORKDIR /app

# Copy site-packages from the builder plus the source tree the editable
# install references.
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY --from=builder /build /app

# Serving documents baked into the image for demo mode. Cloud Run runs
# stateless containers so mounting is impractical — mount BigQuery in prod
# instead. If a data/ folder exists in the build context, copy it.
COPY --chown=aurum:aurum data ./data
COPY --chown=aurum:aurum models ./models

# Health check hits FastAPI's /docs since we haven't defined a custom
# /healthz yet. Change to /healthz once the API adds one.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS "http://localhost:${PORT}/docs" >/dev/null || exit 1

USER aurum
EXPOSE 8080

# Cloud Run passes PORT env var. Locally, defaults to 8080.
CMD ["sh", "-c", "uvicorn api.app:app --host ${HOST} --port ${PORT} --workers ${WEB_CONCURRENCY} --proxy-headers --forwarded-allow-ips='*'"]
