"""Tests for the prediction API (the inference service is mocked)."""
import httpx
from fastapi.testclient import TestClient
from app import main

client = TestClient(main.app)


class FakeResponse:  # pylint: disable=too-few-public-methods
    """Stand-in for an httpx response from the inference service."""

    status_code = 200

    def json(self):
        """Return a fixed prediction."""
        return {"prediction": 1}


def test_health():
    """/health answers ok."""
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_predict_is_stored(monkeypatch):
    """A prediction is returned and saved in the history."""
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse())
    r = client.post("/predict", json={"features": [5.1, 3.5, 1.4, 0.2]})
    assert r.status_code == 200
    assert r.json()["prediction"] == 1

    history = client.get("/predictions")
    assert history.status_code == 200
    assert len(history.json()) >= 1


def test_inference_service_down(monkeypatch):
    """The API returns 503 when the inference service is unreachable."""
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", boom)
    r = client.post("/predict", json={"features": [1.0, 2.0, 3.0, 4.0]})
    assert r.status_code == 503
