import os

os.environ["DATABASE_URL"] = "sqlite:///./test.db"

from fastapi.testclient import TestClient
from app import main

client = TestClient(main.app)


class FakeResponse:
    status_code = 200

    def json(self):
        return {"prediction": 1}


def test_health():
    r = client.get("/auth/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_register():
    r = client.post(
        "/auth/register", json={"email": "test@example.com", "password": "password"}
    )
    assert r.status_code == 201


def test_login():
    r = client.post(
        "/auth/login", json={"username": "test@example.com", "password": "password"}
    )
    assert r.status_code == 200
