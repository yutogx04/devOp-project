import os
from uuid import uuid4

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
    unique_email = f"register_{uuid4().hex[:8]}@example.com"
    r = client.post(
        "/auth/register",
        json={"email": unique_email, "password": "password"},
    )
    assert r.status_code == 201
    assert r.json()["email"] == unique_email

def test_login():
    client.post(
        "/auth/register",
        json={"email": "test@example.com", "password": "password"},
    )
    r = client.post(
        "/auth/login",
        data={"username": "test@example.com", "password": "password"},
    )
    assert r.status_code == 200