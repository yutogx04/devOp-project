# ── Stage 1: build dependencies ──────────────────────────────────
FROM python:3.12-slim AS builder

# Use PyPI by default; override with --build-arg PIP_INDEX_URL=... behind a mirror/proxy.
ARG PIP_INDEX_URL=https://pypi.org/simple

WORKDIR /build
COPY requirements.txt .
RUN pip install \
        --no-cache-dir \
        --index-url "${PIP_INDEX_URL}" \
        --retries 10 \
        --timeout 120 \
        --prefix=/install \
        -r requirements.txt

# ── Stage 2: production image ───────────────────────────────────
FROM python:3.12-slim

LABEL maintainer="Student3 – Database & Storage Engineer"

# Non-root user for security
RUN groupadd -r appuser && useradd -r -g appuser appuser

# Install libpq for psycopg2
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application code, training script, and baseline model
COPY app/ ./app/
COPY model/ ./model/
COPY train_model.py ./

# Generate versioned model artifacts with the image's pinned scikit-learn
RUN python train_model.py

# Environment defaults
ENV MODEL_PATH=/app/model/model.joblib \
    MODELS_DIR=/app/model \
    DEFAULT_MODEL_NAME=iris_rf \
    DEFAULT_MODEL_VERSION=1.0.0 \
    MODEL_VERSION=1.0.0

# Switch to non-root user
USER appuser

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
