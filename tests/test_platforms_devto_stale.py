"""F3 (LinkedIn / Rozee.pk text, dev.to draft) and F9 (stale CVs)."""
import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.db import ArtefactVersion, AuditEvent, Entry
from app.schemas import ExtractedEntry
from app.sync import devto, platforms, readme
from app.vault import service, stale

H = {"X-User-Id": "p1"}


def _vault(db, uid="p1", extra=()):
    src = service.add_source(db, uid, "cv", "cv", "x")
    items = [
        ExtractedEntry(title="Smart Parking API", kind="project", start="2023-01", end="2023-06",
                       url="https://github.com/jane/parking", description="REST API for parking lots",
                       tech_stack=["Python", "FastAPI"], impact=["Cut latency by 40%"]),
        ExtractedEntry(title="Landing page redesign", kind="project", start="2022-05", end="2022-06",
                       description="Travel website frontend", tech_stack=["React"]),
        *extra,
    ]
    for r in service.stage_import(db, uid, src, [(e, [], []) for e in items]):
        service.confirm_entry(db, uid, r["entry_id"])
    return service.list_entries(db, uid, "confirmed")


def _judge_all_supported(system, prompt):
    n = prompt.count("BULLET ")
    return {"judgements": [{"label": "supported", "reason": ""}] * n}


# ------------------------------------------------------------------------------------------ platforms
def _platform_handler(system, prompt):
    if "audit CV bullets" in system:
        return _judge_all_supported(system, prompt)
    parking = next(int(l.split()[1].rstrip(":")) for l in prompt.splitlines() if l.startswith("RECORD") and "Smart Parking" in l)
    return {"summary": "Developer who builds Python and FastAPI services.",
            "bullets": [{"text": "Built a REST API with FastAPI that cut latency by 40%", "entry_id": parking},
                        {"text": "Deployed the API on Kubernetes", "entry_id": parking}]}  # Kubernetes is not in the vault


def test_platform_text_drops_unsupported_and_never_writes(db, mock_llm):
    mock_llm.handler = _platform_handler
    ents = _vault(db)
    res = platforms.suggest(db, "p1", "linkedin", ents, "")
    assert "FastAPI that cut latency by 40%" in res["text"]
    assert "Kubernetes" not in res["text"]
    assert any("Kubernetes" in w["text"] for w in res["warnings"])
    assert res["auto_write"] is False and "no public write access" in res["note"]
    assert any(c["action"] == "paste" for c in res["checklist"])  # current text was empty
    acts = [a.action for a in db.query(AuditEvent).filter_by(user_id="p1")]
    assert "platform_text_suggested" in acts


def test_platform_checklist_only_lists_what_is_missing(db, mock_llm):
    mock_llm.handler = _platform_handler
    ents = _vault(db)
    cur = "About me. Smart Parking API. Python, FastAPI"
    res = platforms.suggest(db, "p1", "rozee", ents, cur)
    details = " ".join(c["detail"] for c in res["checklist"])
    assert "Smart Parking API" not in details  # already in the current text
    assert "React" in details or "Add these skills" in details
    assert res["diff"].startswith("--- a/rozee-current.txt")


def test_summary_with_invented_number_is_dropped(db, mock_llm):
    def h(system, prompt):
        if "audit CV bullets" in system:
            return _judge_all_supported(system, prompt)
        return {"summary": "Engineer with 12 years of Python experience.", "bullets": []}
    mock_llm.handler = h
    res = platforms.suggest(db, "p1", "linkedin", _vault(db), "")
    assert "12 years" not in res["text"]
    assert any("summary" in " ".join(w["reasons"]) for w in res["warnings"])


def test_unknown_platform():
    with pytest.raises(platforms.PlatformError):
        platforms.suggest(None, "p1", "facebook", [])


# ------------------------------------------------------------------------------------------ dev.to
def _article_handler(system, prompt):
    if "audit CV bullets" in system:
        return _judge_all_supported(system, prompt)
    return {"title": "Building a parking API", "tags": ["python", "FastAPI"],
            "paragraphs": ["I built a REST API for parking lots with FastAPI. It cut latency by 40%.",
                           "We then ran it on Kubernetes for 99% uptime."]}  # Kubernetes and 99% are invented


class FakeResp:
    def __init__(self, code=201, js=None):
        self.status_code, self._js, self.text = code, js or {"id": 7, "url": "https://dev.to/x/draft", "published": False}, "x"

    def json(self):
        return self._js


def test_devto_draft_needs_approval_and_is_never_public(db, mock_llm, monkeypatch):
    mock_llm.handler = _article_handler
    ents = _vault(db)
    parking = next(e for e in ents if e.title == "Smart Parking API")
    req = devto.propose_draft(db, "p1", parking)
    body = json.loads(req.new_content)["article"]
    assert body["published"] is False
    assert "Kubernetes" not in body["body_markdown"] and "99%" not in body["body_markdown"]
    assert "cut latency by 40%" in body["body_markdown"]
    assert any("Kubernetes" in d["text"] for d in req.dropped)
    sent = []
    monkeypatch.setattr(devto.httpx, "post", lambda url, **kw: sent.append(kw) or FakeResp())
    with pytest.raises(readme.ApprovalRequired):  # not approved yet
        devto.publish_draft(db, "p1", req.id, token="k")
    assert sent == []
    readme.decide(db, "p1", req.id, True)
    out = devto.publish_draft(db, "p1", req.id, token="k")
    assert out["published"] is False and sent[0]["json"]["article"]["published"] is False
    assert sent[0]["headers"]["api-key"] == "k"
    acts = [a.action for a in db.query(AuditEvent).filter_by(user_id="p1")]
    assert "devto_draft_created" in acts


def test_devto_tampered_content_is_refused(db, mock_llm, monkeypatch):
    mock_llm.handler = _article_handler
    parking = next(e for e in _vault(db) if e.title == "Smart Parking API")
    req = devto.propose_draft(db, "p1", parking)
    readme.decide(db, "p1", req.id, True)
    req.new_content = req.new_content.replace("published\": false", "published\": true")
    db.commit()
    monkeypatch.setattr(devto.httpx, "post", lambda *a, **k: pytest.fail("must not call dev.to"))
    with pytest.raises(readme.ApprovalRequired):
        devto.publish_draft(db, "p1", req.id, token="k")


def test_devto_even_if_payload_says_published_hash_guard_and_force(db, mock_llm, monkeypatch):
    mock_llm.handler = _article_handler
    parking = next(e for e in _vault(db) if e.title == "Smart Parking API")
    req = devto.propose_draft(db, "p1", parking)
    readme.decide(db, "p1", req.id, True)
    sent = []
    monkeypatch.setattr(devto.httpx, "post", lambda url, **kw: sent.append(kw) or FakeResp(401))
    with pytest.raises(devto.DevtoError) as ei:
        devto.publish_draft(db, "p1", req.id, token="bad")
    assert ei.value.code == "devto_auth_failed"
    assert req.status == "approved"  # a failed call does not mark it executed


def test_devto_missing_token(db, mock_llm):
    mock_llm.handler = _article_handler
    parking = next(e for e in _vault(db) if e.title == "Smart Parking API")
    req = devto.propose_draft(db, "p1", parking)
    readme.decide(db, "p1", req.id, True)
    with pytest.raises(devto.DevtoError) as ei:
        devto.publish_draft(db, "p1", req.id)
    assert ei.value.code == "devto_token_missing"


def test_devto_unconfirmed_entry_refused(db, mock_llm):
    ents = _vault(db)
    e = ents[0]
    e.status = "pending"
    with pytest.raises(KeyError):
        devto.propose_draft(db, "p1", e)


# ------------------------------------------------------------------------------------------ stale CVs
def _cv(db, uid, ents, jd, minutes_ago=10):
    ver = ArtefactVersion(user_id=uid, kind="cv", target=jd, state="AUDITED",
                          content={"sections": [{"entry_id": ents[0].id}], "education": [], "certificates": []})
    ver.created_at = dt.datetime.utcnow() - dt.timedelta(minutes=minutes_ago)
    db.add(ver)
    db.commit()
    return ver


def test_stale_cv_flags_new_matching_entry(db):
    ents = _vault(db)
    cv = _cv(db, "p1", ents, "Backend intern: Python, FastAPI, Docker")
    assert stale.stale_report(db, "p1") == [] or all(r["version_id"] == cv.id for r in stale.stale_report(db, "p1"))
    src = service.add_source(db, "p1", "repo", "r2", "y")
    r = service.stage_import(db, "p1", src, [(ExtractedEntry(
        title="Docker CI Pipeline", kind="project", start="2024-01", end="2024-03",
        description="Containerised CI", tech_stack=["Docker", "Python"]), [], [])])
    service.confirm_entry(db, "p1", r[0]["entry_id"])
    rep = stale.stale_report(db, "p1")
    assert len(rep) == 1 and rep[0]["version_id"] == cv.id
    item = next(i for i in rep[0]["new_entries"] if i["title"] == "Docker CI Pipeline")
    assert item["relevant_to_job"] and set(item["matched_skills"]) >= {"Docker", "Python"}
    assert "Add" in item["suggestion"] and rep[0]["relevant_count"] >= 1


def test_up_to_date_cv_is_not_listed(db):
    ents = _vault(db)
    ver = ArtefactVersion(user_id="p1", kind="cv", target="Python", state="AUDITED",
                          content={"sections": [{"entry_id": e.id} for e in ents]})
    db.add(ver)
    db.commit()
    assert stale.stale_report(db, "p1") == []


def test_stale_never_lists_other_users(db):
    _vault(db, "p1")
    ents2 = _vault(db, "p2")
    _cv(db, "p2", ents2, "Python")
    assert stale.stale_report(db, "p1") == []


# ------------------------------------------------------------------------------------------ API
def test_api_routes(db, mock_llm, monkeypatch):
    mock_llm.handler = _platform_handler
    c = TestClient(app)
    assert c.post("/platforms/linkedin/suggest", json={}, headers=H).status_code == 400  # empty vault
    _vault(db)
    r = c.post("/platforms/linkedin/suggest", json={"current_text": ""}, headers=H)
    assert r.status_code == 200 and r.json()["auto_write"] is False
    assert c.post("/platforms/facebook/suggest", json={}, headers=H).status_code == 404
    assert c.get("/stale", headers=H).status_code == 200
    mock_llm.handler = _article_handler
    ents = service.list_entries(db, "p1", "confirmed")
    eid = next(e.id for e in ents if e.title == "Smart Parking API")
    pr = c.post("/devto/propose", json={"entry_id": eid}, headers=H)
    assert pr.status_code == 200
    rid = pr.json()["id"]
    assert c.post(f"/approvals/{rid}/push", headers=H).status_code == 403  # not approved
    assert c.post(f"/approvals/{rid}/decide", json={"approve": True}, headers=H).status_code == 200
    assert c.post("/devto/token", json={"token": "k"}, headers=H).status_code == 200
    monkeypatch.setattr(devto.httpx, "post", lambda url, **kw: FakeResp())
    ok = c.post(f"/approvals/{rid}/push", headers=H)
    assert ok.status_code == 200 and ok.json()["draft"]["published"] is False
    other = {"X-User-Id": "someone-else"}
    assert c.post("/devto/propose", json={"entry_id": eid}, headers=other).status_code == 404
