import os
import pytest

os.environ["DATABASE_URL"] = "sqlite:///./test.db"

from fastapi.testclient import TestClient
from app import main
from app.database import SessionLocal
from app.models import Model, Prediction

client = TestClient(main.app)


class FakeResponse:
    status_code = 200

    def json(self):
        return {"prediction": 1}

@pytest.fixture(autouse=True)
def fake_auth():
    main.app.dependency_overrides[main.get_current_user_id] = lambda: 1
    yield
    main.app.dependency_overrides.clear()


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_predict_is_stored(monkeypatch):
    monkeypatch.setattr(main.httpx, "post", lambda *a, **k: FakeResponse())
    r = client.post("/predict", json={"features": [5.1, 3.5, 1.4, 0.2]})
    assert r.status_code == 200
    assert r.json()["prediction"] == 1

    history = client.get("/predictions")
    assert history.status_code == 200
    assert len(history.json()) >= 1


def test_inference_service_down(monkeypatch):
    def boom(*a, **k):
        raise main.httpx.ConnectError("down")

    monkeypatch.setattr(main.httpx, "post", boom)
    r = client.post("/predict", json={"features": [1.0, 2.0, 3.0, 4.0]})
    assert r.status_code == 503


def test_predict_forwards_model_selection(monkeypatch):
    captured = {}

    class ModelResponse:
        status_code = 200

        def json(self):
            return {
                "prediction": 2,
                "model_name": "iris_logreg",
                "model_version": "1.0.0",
            }

    def fake_post(url, json=None, timeout=10):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return ModelResponse()

    monkeypatch.setattr(main.httpx, "post", fake_post)
    r = client.post(
        "/predict",
        json={
            "features": [5.1, 3.5, 1.4, 0.2],
            "model_name": "iris_logreg",
            "version": "1.0.0",
        },
    )
    assert r.status_code == 200
    assert captured["json"]["model_name"] == "iris_logreg"
    assert captured["json"]["version"] == "1.0.0"
    assert r.json()["model_name"] == "iris_logreg"
    assert r.json()["model_version"] == "1.0.0"


def test_list_models_proxy(monkeypatch):
    class ModelsListResponse:
        status_code = 200

        def json(self):
            return {"models": [{"name": "iris_rf", "version": "1.0.0", "loaded": False}]}

    monkeypatch.setattr(main.httpx, "get", lambda *a, **k: ModelsListResponse())
    r = client.get("/models")
    assert r.status_code == 200
    assert len(r.json()["models"]) == 1
    assert r.json()["models"][0]["name"] == "iris_rf"


def test_predict_links_model_metadata(monkeypatch):
    model_name = "prediction-fk-test"
    with SessionLocal() as db:
        model = Model(name=model_name, version="1.0.0")
        db.add(model)
        db.commit()
        db.refresh(model)
        model_id = model.id

    class ModelResponse:
        status_code = 200

        def json(self):
            return {
                "prediction": 1,
                "model_name": model_name,
                "model_version": "1.0.0",
            }

    monkeypatch.setattr(main.httpx, "post", lambda *a, **k: ModelResponse())
    response = client.post("/predict", json={"features": [5.1, 3.5, 1.4, 0.2]})
    assert response.status_code == 200
    assert response.json()["model_id"] == model_id

    with SessionLocal() as db:
        stored = db.query(Prediction).filter(Prediction.id == response.json()["id"]).one()
        assert stored.model_id == model_id
        db.delete(stored)
        db.delete(db.query(Model).filter(Model.id == model_id).one())
        db.commit()


def test_metrics_endpoint():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "ml_predictions_total" in response.text
