import os
import time
import httpx
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.models import Prediction

INFERENCE_URL = os.getenv("INFERENCE_URL", "http://localhost:8001")

Base.metadata.create_all(bind=engine)
app = FastAPI(title="Prediction API")


class Features(BaseModel):
    features: list[float]
    model_name: str | None = None
    version: str | None = None


class ModelLoadRequest(BaseModel):
    model_name: str
    version: str | None = None
    force_reload: bool = False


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
def predict(data: Features, db: Session = Depends(get_db)):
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

    record = Prediction(features=data.features, prediction=result, latency_ms=latency_ms)
    db.add(record)
    db.commit()
    db.refresh(record)

    return {
        "id": record.id,
        "prediction": result,
        "model_name": body.get("model_name") or data.model_name,
        "model_version": body.get("model_version") or data.version,
        "latency_ms": round(latency_ms, 2),
    }


@app.get("/predictions")
def list_predictions(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.query(Prediction).order_by(Prediction.id.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "features": r.features,
            "prediction": r.prediction,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
