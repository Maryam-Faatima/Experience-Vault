from app import db as dbm
from app.vault import drift, service, skill_proof


def _entry(db, uid, title, stack, source, desc=""):
    e = dbm.Entry(user_id=uid, kind="project", title=title, description=desc, tech_stack=stack, status="confirmed")
    db.add(e)
    db.flush()
    db.add(dbm.EvidenceLink(entry_id=e.id, source_id=source.id, field="*"))
    db.commit()
    return e


def test_skill_proof_levels(db):
    cv = service.add_source(db, "u", "cv", "cv.pdf", "Built a dashboard with React and Docker.")
    _entry(db, "u", "Dash", ["React", "Kubernetes"], cv)
    r = skill_proof.skill_proof(db, "u")
    st = {s["skill"]: s["status"] for s in r["skills"]}
    assert st["React"] == "verified" and st["Kubernetes"] == "self_stated"
    assert r["counts"]["verified"] == 1 and r["total"] == 2


def test_skill_proof_unsupported(db):
    e = dbm.Entry(user_id="u", kind="project", title="X", tech_stack=["Python"], status="confirmed")
    db.add(e)
    db.commit()
    assert skill_proof.skill_proof(db, "u")["skills"][0]["status"] == "unsupported"


def test_drift_needs_both_sources(db):
    cv = service.add_source(db, "u", "cv", "cv.pdf", "Python")
    _entry(db, "u", "Alpha", ["Python"], cv)
    assert drift.drift_report(db, "u")["comparable"] is False


def test_drift_findings_and_score(db):
    cv = service.add_source(db, "u", "cv", "cv.pdf", "Python")
    gh = service.add_source(db, "u", "repo", "github", "Docker")
    _entry(db, "u", "Alpha tracker", ["Python", "SQL"], cv)
    _entry(db, "u", "Beta crawler", ["Python", "Docker"], gh)
    r = drift.drift_report(db, "u")
    types = {f["type"] for f in r["findings"]}
    assert {"repo_skill_missing_from_cv", "cv_skill_without_repo", "repo_not_on_cv"} <= types
    assert r["score"] < 100


def test_drift_clean(db):
    cv = service.add_source(db, "u", "cv", "cv.pdf", "Python")
    gh = service.add_source(db, "u", "repo", "github", "Python")
    _entry(db, "u", "Alpha tracker", ["Python"], cv)
    _entry(db, "u", "Alpha tracker", ["Python"], gh)
    assert drift.drift_report(db, "u")["score"] == 100


def test_routes(db):
    from fastapi.testclient import TestClient
    from app.api import app
    c = TestClient(app)
    h = {"X-User-Id": "nobody"}
    assert c.get("/drift", headers=h).status_code == 200
    assert c.get("/skills/verified", headers=h).json()["total"] == 0
