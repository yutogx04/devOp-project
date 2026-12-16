# devOp-project

## Local Compose

Copy `.env.example` to `.env`, then run:

```sh
docker compose up --build
```

The GUI is available at `http://localhost:8080`. Prediction and inference
Prometheus metrics are exposed at `http://localhost:8000/metrics` and
`http://localhost:8001/metrics`.

## Optional MinIO model storage

Set `MODEL_STORAGE_BACKEND=minio` in `.env`, then start the optional profile:

```sh
docker compose --profile minio up --build
```

The inference service seeds missing model objects from its bundled artifacts
and downloads them to a local cache when loading. The Compose profile builds
the last AGPL MinIO community release from source; that upstream repository is
archived, so this profile is for local development only, not production.

## Container vulnerability scans

The Trivy workflow builds and scans the service images on pushes and pull
requests targeting `main` or `dev`.