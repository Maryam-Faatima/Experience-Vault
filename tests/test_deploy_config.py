"""Settings that only matter once the app is deployed (Supabase URL, browser origins)."""
import importlib

from fastapi.testclient import TestClient


def test_postgres_urls_get_a_driver(monkeypatch):
    import app.config as cfg
    for given in ("postgres://u:p@h:5432/db", "postgresql://u:p@h:5432/db"):
        monkeypatch.setenv("DATABASE_URL", given)
        assert importlib.reload(cfg).settings.database_url == "postgresql+psycopg2://u:p@h:5432/db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///x.db")
    assert importlib.reload(cfg).settings.database_url == "sqlite:///x.db"
    monkeypatch.delenv("DATABASE_URL")
    importlib.reload(cfg)


def test_cors_preflight_allows_bearer_header_from_a_listed_origin():
    from app.api import app
    from app.config import settings
    origin = settings.cors_origins[0]
    r = TestClient(app).options("/auth/login", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                                       "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == origin
    assert "authorization" in r.headers["access-control-allow-headers"].lower()


def test_cors_preflight_refuses_an_unlisted_origin():
    from app.api import app
    r = TestClient(app).options("/auth/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers
