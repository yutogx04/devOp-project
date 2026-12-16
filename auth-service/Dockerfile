FROM python:3.12-slim AS builder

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

FROM python:3.12-slim

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -r appuser \
    && useradd -r -g appuser appuser

WORKDIR /app
COPY --from=builder /install /usr/local
COPY app/ ./app/

USER appuser
EXPOSE 8002

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]