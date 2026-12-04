"""Deleting an account or all data removes everything stored about the user (privacy claim in the README)."""
from fastapi.testclient import TestClient

from app.api import app
from app.db import ApprovalRequest, ArtefactVersion, AuditEvent, Entry, Source, UsageLog, UserToken
from app.schemas import ExtractedEntry
from app.security import store_token
from app.vault import service

H = {"X-User-Id": "d1"}


def _fill(db, uid):
    src = service.add_source(db, uid, "cv", "cv", "x")
    for r in service.stage_import(db, uid, src, [(ExtractedEntry(title="Smart Parking API", kind="project",
                                                                 description="API", tech_stack=["Python"]), [], [])]):
        service.confirm_entry(db, uid, r["entry_id"])
    db.add(ArtefactVersion(user_id=uid, kind="cv", target="job", content={"summary": "private text"}))
    db.add(ApprovalRequest(user_id=uid, action="push_readme", target="a/b:README.md", diff="+x", diff_hash="h",
                           new_content="x", status="pending"))
    db.add(UsageLog(user_id=uid, task="extract", provider="mock", model="m", latency_s=0.1))
    store_token(db, uid, "github", "tok")
    db.commit()


def _counts(db, uid):
    return {m.__name__: db.query(m).filter_by(user_id=uid).count()
            for m in (Entry, Source, ArtefactVersion, ApprovalRequest, UsageLog, UserToken, AuditEvent)}


def test_delete_me_removes_everything_for_that_user_only(db):
    _fill(db, "d1")
    _fill(db, "d2")
    r = TestClient(app).delete("/me", headers=H)
    assert r.status_code == 200
    db.expire_all()
    c = _counts(db, "d1")
    assert all(v == 0 for k, v in c.items() if k != "AuditEvent"), c
    assert c["AuditEvent"] == 1  # only the line saying that the data was deleted
    other = _counts(db, "d2")
    assert other["Entry"] == 1 and other["ArtefactVersion"] == 1 and other["ApprovalRequest"] == 1 and other["UserToken"] == 1
