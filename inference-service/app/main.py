"""FastAPI inference service exposing ML predictions via a dynamic ModelFactory."""

from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from prometheus_fastapi_instrumentator import Instrumentator

from app.model_factory import (
    FeatureCountError,
    InvalidModelIdentifierError,
    ModelFactory,
    ModelLoadError,
    ModelNotFoundError,
    SqlModelRegistry,
)
from app.model_store import MinioModelStore

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_PATH = os.getenv("MODEL_PATH", os.path.join(BASE_DIR, "model", "model.joblib"))
MODELS_DIR = os.getenv("MODELS_DIR", os.path.join(BASE_DIR, "model"))
DEFAULT_MODEL_NAME = os.getenv("DEFAULT_MODEL_NAME", "iris_rf")
DEFAULT_MODEL_VERSION = os.getenv(
    "DEFAULT_MODEL_VERSION", os.getenv("MODEL_VERSION", "1.0.0")
)
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
MODEL_STORAGE_BACKEND = os.getenv("MODEL_STORAGE_BACKEND", "local").strip().lower()


def build_factory(database_url: str = DATABASE_URL) -> ModelFactory:
    """Create and synchronize the ModelFactory with optional SQL metadata tracking."""
    artifact_store = None
    if MODEL_STORAGE_BACKEND == "minio":
        artifact_store = MinioModelStore(
            endpoint=os.getenv("MINIO_ENDPOINT", "garage:3900"),
            access_key=os.getenv(
                "MINIO_ACCESS_KEY", "GK00000000000000000000000000000000"
            ),
            secret_key=os.getenv(
                "MINIO_SECRET_KEY",
                "0000000000000000000000000000000000000000000000000000000000000000",
            ),
            bucket=os.getenv("MINIO_BUCKET", "mlops-models"),
            secure=os.getenv("MINIO_SECURE", "false").strip().lower() == "true",
        )
    elif MODEL_STORAGE_BACKEND != "local":
        raise ValueError(f"Unsupported MODEL_STORAGE_BACKEND: {MODEL_STORAGE_BACKEND}")

    registry = SqlModelRegistry(database_url) if database_url else None
    model_factory = ModelFactory(
        models_dir=MODELS_DIR,
        default_model_name=DEFAULT_MODEL_NAME,
        default_model_version=DEFAULT_MODEL_VERSION,
        legacy_model_path=MODEL_PATH,
        registry=registry,
        artifact_store=artifact_store,
    )
    model_factory.sync_registry()
    return model_factory


factory = build_factory()
app = FastAPI(title="Inference Service")
Instrumentator().instrument(app).expose(app, include_in_schema=False)


class Features(BaseModel):
    """Prediction payload with optional target model name and version."""

    features: list[float]
    model_name: str | None = None
    version: str | None = None


class ModelSelector(BaseModel):
    """Payload identifying a model artifact for load/unload operations."""

    model_name: str
    version: str | None = None
    force_reload: bool = False


class ModelRegisterRequest(BaseModel):
    """Payload to register model metadata in SQL without eager loading."""

    model_name: str
    version: str
    n_features: int | None = None
    file_path: str | None = None


def _handle_factory_error(exc: Exception) -> HTTPException:
    if isinstance(exc, InvalidModelIdentifierError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, ModelNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FeatureCountError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, ModelLoadError):
        return HTTPException(status_code=500, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness and readiness probe endpoint."""
    return {"status": "ok"}


@app.get("/models")
def list_models() -> dict[str, list[dict[str, Any]]]:
    """List available models discovered on disk and in SQL metadata."""
    return {"models": factory.list_models()}


@app.post("/models/register")
def register_model(payload: ModelRegisterRequest) -> dict[str, Any]:
    """Register model metadata in SQL for an existing joblib artifact."""
    try:
        meta = factory.register_model(
            name=payload.model_name,
            version=payload.version,
            n_features=payload.n_features,
            file_path=payload.file_path,
        )
    except (InvalidModelIdentifierError, ModelNotFoundError) as exc:
        raise _handle_factory_error(exc) from exc

    return {
        "status": "registered",
        "model": {
            "id": meta.model_id,
            "name": meta.name,
            "version": meta.version,
            "n_features": meta.n_features,
            "file_path": meta.file_path,
        },
    }


@app.post("/models/load")
def load_model(payload: ModelSelector) -> dict[str, Any]:
    """Dynamically load (or reload) a model on demand."""
    try:
        loaded = factory.load_model(
            name=payload.model_name,
            version=payload.version,
            force_reload=payload.force_reload,
        )
    except (InvalidModelIdentifierError, ModelNotFoundError, ModelLoadError) as exc:
        raise _handle_factory_error(exc) from exc

    return {"status": "loaded", "model": loaded.info()}


@app.post("/models/unload")
def unload_model(payload: ModelSelector) -> dict[str, Any]:
    """Evict a loaded model from the in-memory factory cache."""
    try:
        removed = factory.unload_model(
            name=payload.model_name,
            version=payload.version,
        )
    except InvalidModelIdentifierError as exc:
        raise _handle_factory_error(exc) from exc

    return {
        "status": "unloaded" if removed else "not_loaded",
        "model_name": payload.model_name,
        "version": payload.version or factory.default_model_version,
    }


@app.get("/model-info")
def model_info(
    model_name: str | None = None,
    version: str | None = None,
) -> dict[str, Any]:
    """Return metadata for the default or requested model (loading lazily if needed)."""
    try:
        loaded = factory.get_model(name=model_name, version=version)
    except (InvalidModelIdentifierError, ModelNotFoundError, ModelLoadError) as exc:
        raise _handle_factory_error(exc) from exc
    return loaded.info()


@app.post("/predict")
def predict(data: Features) -> dict[str, Any]:
    """Run inference using the default or dynamically selected model."""
    try:
        loaded = factory.get_model(name=data.model_name, version=data.version)
        prediction = loaded.predict(data.features)
    except (
        InvalidModelIdentifierError,
        ModelNotFoundError,
        FeatureCountError,
        ModelLoadError,
    ) as exc:
        raise _handle_factory_error(exc) from exc

    return {
        "prediction": prediction,
        "model_name": loaded.metadata.name,
        "model_version": loaded.metadata.version,
    }
