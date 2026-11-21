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
