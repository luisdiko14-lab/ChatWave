import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test-chatwave.db")
    with TestClient(app) as test_client:
        yield test_client


def test_register_login_and_profile(client):
    registered = client.post("/auth/register", json={
        "email": "Coder@Example.com",
        "password": "correct-horse-battery-staple",
        "display_name": "  Coder  ",
    })
    assert registered.status_code == 201
    payload = registered.json()
    assert payload["user"]["email"] == "coder@example.com"
    assert payload["user"]["display_name"] == "Coder"
    assert payload["access_token"]

    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    profile = client.get("/users/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["email"] == "coder@example.com"

    updated = client.patch("/users/me", headers=headers, json={
        "display_name": "ChatWave Creator",
        "bio": "Building something cool.",
    })
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "ChatWave Creator"
    assert updated.json()["bio"] == "Building something cool."

    logged_in = client.post("/auth/login", json={
        "email": "CODER@example.com",
        "password": "correct-horse-battery-staple",
    })
    assert logged_in.status_code == 200
    assert logged_in.json()["user"]["id"] == payload["user"]["id"]


def test_duplicate_email_and_bad_password(client):
    body = {"email": "same@example.com", "password": "a-long-safe-password", "display_name": "Same"}
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/register", json=body).status_code == 409
    assert client.post("/auth/login", json={
        "email": "same@example.com", "password": "incorrect-password"
    }).status_code == 401


def test_authentication_is_required(client):
    assert client.get("/users/me").status_code == 401


def test_profile_rejects_null_required_fields(client):
    created = client.post("/auth/register", json={
        "email": "profile@example.com",
        "password": "another-long-password",
        "display_name": "Profile",
    }).json()
    headers = {"Authorization": f"Bearer {created['access_token']}"}
    assert client.patch("/users/me", headers=headers, json={"display_name": None}).status_code == 422


def test_password_policy(client):
    weak = client.post("/auth/register", json={
        "email": "weak@example.com", "password": "short", "display_name": "Weak"
    })
    assert weak.status_code == 422
