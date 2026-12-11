"""Inference service: loads the trained model and serves predictions over HTTP."""
import os
import joblib
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_PATH = os.getenv("MODEL_PATH", os.path.join(BASE_DIR, "model", "model.joblib"))
MODEL_VERSION = os.getenv("MODEL_VERSION", "1.0.0")

model = joblib.load(MODEL_PATH)
app = FastAPI(title="Inference Service")


class Features(BaseModel):
    """Request body: the feature vector to classify."""

    features: list[float]


@app.get("/health")
def health():
    """Liveness/readiness check."""
    return {"status": "ok"}


@app.get("/model-info")
def model_info():
    """Describe the loaded model."""
    return {
        "model": type(model).__name__,
        "version": MODEL_VERSION,
        "n_features": int(model.n_features_in_),
        "classes": [int(c) for c in model.classes_],
    }


@app.post("/predict")
def predict(data: Features):
    """Return the predicted class for one feature vector."""
    if len(data.features) != model.n_features_in_:
        raise HTTPException(
            status_code=422,
            detail=f"Expected {model.n_features_in_} features, got {len(data.features)}",
        )
    prediction = model.predict([data.features])[0]
    return {"prediction": int(prediction)}
