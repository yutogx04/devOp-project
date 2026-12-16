# devOp-project

## Local Compose

Copy `.env.example` to `.env`, then run:

```sh
docker compose up --build
```

The GUI is available at `http://localhost:8080`. Prediction and inference
Prometheus metrics are exposed at `http://localhost:8000/metrics` and
`http://localhost:8001/metrics`.

## Optional S3-compatible model storage

Set `MODEL_STORAGE_BACKEND=minio` in `.env`, then start the optional profile:

```sh
docker compose --profile object-storage up --build
```

The inference service seeds missing model objects from its bundled artifacts
and downloads them to a local cache when loading. The profile runs Garage as a
single-node local S3-compatible server; the inference service continues to use
the MinIO SDK. This profile is for local development only, not production.
Change the example credentials in `.env` before exposing the service.

## Container vulnerability scans

The Trivy workflow builds and scans the service images on pushes and pull
requests targeting `main` or `dev`.