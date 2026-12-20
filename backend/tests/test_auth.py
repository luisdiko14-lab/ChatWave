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



def create_account(client, email, display_name):
    response = client.post("/auth/register", json={
        "email": email,
        "password": "a-very-long-test-password",
        "display_name": display_name,
    })
    assert response.status_code == 201
    data = response.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_persistent_direct_chat_messages_and_reactions(client):
    first_id, first_headers = create_account(client, "first@example.com", "First")
    second_id, second_headers = create_account(client, "second@example.com", "Second")

    created = client.post("/conversations", headers=first_headers, json={
        "kind": "direct",
        "member_ids": [second_id],
    })
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    assert created.json()["member_count"] == 2

    # Direct conversations are reused instead of duplicated.
    again = client.post("/conversations", headers=first_headers, json={
        "kind": "direct",
        "member_ids": [second_id],
    })
    assert again.status_code == 201
    assert again.json()["id"] == conversation_id

    sent = client.post(f"/conversations/{conversation_id}/messages",
        headers=first_headers, json={"body": "Hello from ChatWave"})
    assert sent.status_code == 201
    message_id = sent.json()["id"]

    history = client.get(f"/conversations/{conversation_id}/messages", headers=second_headers)
    assert history.status_code == 200
    assert history.json()[0]["body"] == "Hello from ChatWave"
    assert history.json()[0]["sender_id"] == first_id

    reaction = client.post(f"/messages/{message_id}/reactions",
        headers=second_headers, json={"reaction": "💜"})
    assert reaction.status_code == 200
    assert reaction.json()["user_id"] == second_id

    listed = client.get("/conversations", headers=second_headers)
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == conversation_id


def test_conversation_membership_is_enforced(client):
    _, first_headers = create_account(client, "owner@example.com", "Owner")
    second_id, second_headers = create_account(client, "member@example.com", "Member")
    outsider_id, outsider_headers = create_account(client, "outsider@example.com", "Outsider")

    created = client.post("/conversations", headers=first_headers, json={
        "kind": "group", "title": "Private group", "member_ids": [second_id]
    })
    conversation_id = created.json()["id"]
    assert client.get(f"/conversations/{conversation_id}/messages", headers=outsider_headers).status_code == 404
    assert client.post(f"/conversations/{conversation_id}/messages",
        headers=outsider_headers, json={"body": "intrusion"}).status_code == 404
    assert client.get(f"/conversations/{conversation_id}", headers=second_headers).status_code == 200
