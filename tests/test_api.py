from fastapi.testclient import TestClient

from app import db as dbm
from app.api import app

CV = "[page 1]\nSmart Parking API\nBuilt a REST API in Python with FastAPI. Jan 2023 - Jun 2023\n"


def test_api_flow(db, mock_llm):
    c = TestClient(app)
    mock_llm.handler = lambda s, p: {"entries": [{"title": "Smart Parking API", "kind": "project", "start": "2023-01",
                                                  "end": "2023-06", "tech_stack": ["Python", "FastAPI"],
                                                  "description": "REST API", "span": "Built a REST API"}]}
    r = c.post("/import/text", json={"name": "cv", "text": CV, "kind": "cv"}, headers={"X-User-Id": "t1"})
    assert r.status_code == 200
    eid = r.json()["entries"][0]["entry_id"]
    assert r.json()["entries"][0]["missing"]        # role / impact flagged for the user to verify
    assert c.post(f"/entries/{eid}/confirm", headers={"X-User-Id": "t1"}).json()["status"] == "confirmed"
    # another user cannot see it
    assert c.get("/entries", headers={"X-User-Id": "other"}).json() == []

    def handler(system, prompt):
        if "list its requirements" in system:
            return {"title": "", "requirements": [{"text": "Python", "skills": ["python"], "priority": "must"}]}
        if "audit CV bullets" in system:
            return {"judgements": [{"label": "supported", "reason": ""}]}
        return {"summary": "", "bullets": [{"text": "Built a REST API in Python with FastAPI", "entry_id": eid, "claims": []}]}
    mock_llm.handler = handler
    cv = c.post("/cv/generate", json={"job_description": "Python developer"}, headers={"X-User-Id": "t1"}).json()
    assert cv["sections"][0]["bullets"]
    pdf = c.get(f"/cv/{cv['version_id']}/export?fmt=pdf", headers={"X-User-Id": "t1"})
    assert pdf.content[:4] == b"%PDF"
    assert c.get(f"/cv/{cv['version_id']}/export", headers={"X-User-Id": "other"}).status_code == 404
    assert c.delete("/me", headers={"X-User-Id": "t1"}).json()["deleted"]
    assert c.get("/entries", headers={"X-User-Id": "t1"}).json() == []


def test_push_endpoint_requires_approval(db, mock_llm):
    c = TestClient(app)
    r = c.post("/sync/readme/propose", json={"owner": "jane"}, headers={"X-User-Id": "t2"}) if False else None
    # create an approval directly (no network in tests) and try to push it unapproved
    from app.db import ApprovalRequest
    s = dbm.session()
    req = ApprovalRequest(user_id="t2", action="push_readme", target="jane/jane:README.md", diff="d", diff_hash="h",
                          new_content="n", status="pending")
    s.add(req); s.commit()
    assert c.post(f"/approvals/{req.id}/push", headers={"X-User-Id": "t2"}).status_code == 403


def test_crash_still_reaches_the_page_with_cors(db, monkeypatch):
    """An unhandled error must keep its CORS header, or the browser reports a fake CORS problem."""
    from app import api as api_mod
    c = TestClient(app, raise_server_exceptions=False)
    monkeypatch.setattr(api_mod.service, "list_entries", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    r = c.get("/entries", headers={"X-User-Id": "t3", "Origin": "http://localhost:5173"})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_github_push_errors_are_explained():
    import httpx
    from app.sync.github import explain
    req = httpx.Request("PUT", "https://api.github.com/repos/jane/jane/contents/README.md")
    assert explain(httpx.Response(401, request=req), "update", "jane", "jane", False).code == "github_token_missing"
    assert explain(httpx.Response(403, request=req), "update", "jane", "jane", True).code == "github_forbidden"
    assert explain(httpx.Response(404, request=req), "update", "jane", "jane", True).code == "github_repo_not_found"


def test_delete_entry_and_other_users_cannot(db, mock_llm):
    c = TestClient(app)
    mock_llm.handler = lambda s, p: {"entries": [{"title": "Smart Parking API", "kind": "project", "start": "2023-01",
                                                  "end": "2023-06", "description": "REST API", "span": "Built a REST API"}]}
    r = c.post("/import/text", json={"name": "cv", "text": CV, "kind": "cv"}, headers={"X-User-Id": "t2"})
    eid = r.json()["entries"][0]["entry_id"]
    assert c.delete(f"/entries/{eid}", headers={"X-User-Id": "other"}).status_code == 404
    assert c.delete(f"/entries/{eid}", headers={"X-User-Id": "t2"}).json() == {"deleted": True}
    assert c.get("/entries", headers={"X-User-Id": "t2"}).json() == []
    assert c.delete(f"/entries/{eid}", headers={"X-User-Id": "t2"}).status_code == 404
