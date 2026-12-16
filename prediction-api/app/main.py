import os
import time
import httpx
import jwt
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from prometheus_client import Counter, Histogram
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.models import Model, Prediction

INFERENCE_URL = os.getenv("INFERENCE_URL", "http://localhost:8001")
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-secret-change-me")
JWT_ALGORITHM = "HS256"

Base.metadata.create_all(bind=engine)
if "model_id" not in {column["name"] for column in inspect(engine).get_columns("predictions")}:
    try:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE predictions ADD COLUMN model_id INTEGER REFERENCES models(id)")
            )
    except SQLAlchemyError:
        if "model_id" not in {
            column["name"] for column in inspect(engine).get_columns("predictions")
        }:
            raise

app = FastAPI(title="Prediction API")
bearer_scheme = HTTPBearer()
PREDICTIONS_TOTAL = Counter(
    "ml_predictions_total",
    "Number of prediction requests by result.",
    labelnames=("result",),
)
PREDICTION_DURATION_SECONDS = Histogram(
    "ml_prediction_duration_seconds",
    "Time spent handling prediction requests.",
)
Instrumentator().instrument(app).expose(app, include_in_schema=False)


class Features(BaseModel):
    features: list[float]
    model_name: str | None = None
    version: str | None = None


class ModelLoadRequest(BaseModel):
    model_name: str
    version: str | None = None
    force_reload: bool = False


def get_current_user_id(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)) -> int:
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/models")
def list_models():
    try:
        resp = httpx.get(f"{INFERENCE_URL}/models", timeout=10)
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503, detail="Inference service unavailable"
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Inference service error")
    return resp.json()


@app.post("/models/load")
def load_model(payload: ModelLoadRequest):
    try:
        resp = httpx.post(
            f"{INFERENCE_URL}/models/load",
            json=payload.model_dump(exclude_none=True),
            timeout=10,
        )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503, detail="Inference service unavailable"
        ) from exc

    if resp.status_code in (400, 404, 422):
        raise HTTPException(
            status_code=resp.status_code,
            detail=resp.json().get("detail", "Model load error"),
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Inference service error")
    return resp.json()


@app.post("/predict")
def predict(
    data: Features,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    request_started = time.perf_counter()
    succeeded = False
    try:
        start = time.perf_counter()
        forward_payload: dict = {"features": data.features}
        if data.model_name is not None:
            forward_payload["model_name"] = data.model_name
        if data.version is not None:
            forward_payload["version"] = data.version

        try:
            resp = httpx.post(
                f"{INFERENCE_URL}/predict",
                json=forward_payload,
                timeout=10,
            )
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=503, detail="Inference service unavailable"
            ) from exc

        if resp.status_code == 422:
            raise HTTPException(status_code=422, detail="Invalid input features")
        if resp.status_code in (400, 404):
            raise HTTPException(
                status_code=resp.status_code,
                detail=resp.json().get("detail", "Model selection error"),
            )
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="Inference service error")

        body = resp.json()
        result = body["prediction"]
        latency_ms = (time.perf_counter() - start) * 1000
        model_name = body.get("model_name") or data.model_name
        model_version = body.get("model_version") or data.version
        model_id = None
        if model_name is not None and model_version is not None:
            model_id = (
                db.query(Model.id)
                .filter(Model.name == model_name, Model.version == model_version)
                .scalar()
            )

        record = Prediction(
            user_id=user_id,
            model_id=model_id,
            features=data.features,
            prediction=result,
            latency_ms=latency_ms,
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        succeeded = True
        return {
            "id": record.id,
            "user_id": record.user_id,
            "model_id": record.model_id,
            "prediction": result,
            "model_name": model_name,
            "model_version": model_version,
            "latency_ms": round(latency_ms, 2),
        }
    finally:
        PREDICTIONS_TOTAL.labels(result="success" if succeeded else "error").inc()
        PREDICTION_DURATION_SECONDS.observe(time.perf_counter() - request_started)


@app.get("/predictions")
def list_predictions(
    limit: int = 50,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Prediction)
        .filter(Prediction.user_id == user_id)
        .order_by(Prediction.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "model_id": r.model_id,
            "features": r.features,
            "prediction": r.prediction,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]