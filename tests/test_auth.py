from fastapi.testclient import TestClient

from app.api import app
from app.config import settings


def test_signup_login_and_protected_routes(db):
    c = TestClient(app)
    r = c.post("/auth/signup", json={"email": "Noor@Example.com", "password": "longenough1", "name": "Noor"})
    assert r.status_code == 200
    token = r.json()["token"]
    assert r.json()["user"]["email"] == "noor@example.com"

    dup = c.post("/auth/signup", json={"email": "noor@example.com", "password": "longenough1"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "email_taken"

    bad = c.post("/auth/login", json={"email": "noor@example.com", "password": "wrong-password"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "bad_credentials"

    ok = c.post("/auth/login", json={"email": "noor@example.com", "password": "longenough1"})
    h = {"Authorization": f"Bearer {ok.json()['token']}"}
    assert c.get("/auth/me", headers=h).json()["name"] == "Noor"
    assert c.get("/entries", headers={"Authorization": f"Bearer {token}"}).json() == []


def test_errors_are_explained(db):
    c = TestClient(app)
    r = c.get("/entries")
    body = r.json()["error"]
    assert r.status_code == 401 and body["code"] == "not_authenticated" and body["hint"]

    r = c.get("/entries", headers={"Authorization": "Bearer not-a-token"})
    assert r.json()["error"]["code"] == "invalid_token"

    weak = c.post("/auth/signup", json={"email": "a@b.co", "password": "short"})
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"


def test_header_auth_is_off_unless_enabled(db):
    c = TestClient(app)
    settings.allow_header_auth = False
    try:
        assert c.get("/entries", headers={"X-User-Id": "someone"}).status_code == 401
    finally:
        settings.allow_header_auth = True
