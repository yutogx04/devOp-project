import os
import time
import httpx
import jwt
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.models import Prediction

INFERENCE_URL = os.getenv("INFERENCE_URL", "http://localhost:8001")
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-secret-change-me")
JWT_ALGORITHM = "HS256"

Base.metadata.create_all(bind=engine)
app = FastAPI(title="Prediction API")
bearer_scheme = HTTPBearer()


class Features(BaseModel):
    features: list[float]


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


@app.post("/predict")
def predict(
    data: Features,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    start = time.perf_counter()
    try:
        resp = httpx.post(
            f"{INFERENCE_URL}/predict",
            json={"features": data.features},
            timeout=10,
        )
    except httpx.RequestError:
        raise HTTPException(status_code=503, detail="Inference service unavailable")

    if resp.status_code == 422:
        raise HTTPException(status_code=422, detail="Invalid input features")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Inference service error")

    result = resp.json()["prediction"]
    latency_ms = (time.perf_counter() - start) * 1000

    record = Prediction(
        user_id=user_id,
        features=data.features,
        prediction=result,
        latency_ms=latency_ms,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return {
        "id": record.id,
        "user_id": record.user_id,
        "prediction": result,
        "latency_ms": round(latency_ms, 2),
    }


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
            "features": r.features,
            "prediction": r.prediction,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]