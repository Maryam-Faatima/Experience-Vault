import json

from app.schemas import Bullet, Claim, ExtractedEntry
from app.tailor import export
from app.tailor.auditor import rule_audit
from app.tailor.retrieval import retrieve, rrf
from app.tailor.writer import generate_cv
from app.vault import service

JD = "We need a backend intern with Python, FastAPI and Docker. Nice to have: Kubernetes."


def _vault(db):
    src = service.add_source(db, "u1", "cv", "cv", "x")
    items = [
        ExtractedEntry(title="Smart Parking API", kind="project", role="Developer", start="2023-01", end="2023-06",
                       description="REST API for parking lots", tech_stack=["Python", "FastAPI", "Docker"],
                       impact=["Reduced lookup latency by 40%"]),
        ExtractedEntry(title="Image restoration autoencoder", kind="project", start="2023-09", end="2023-12",
                       description="Denoising autoencoders on CelebA", tech_stack=["PyTorch"]),
        ExtractedEntry(title="Landing page redesign", kind="project", start="2022-05", end="2022-06",
                       description="Travel website frontend", tech_stack=["React", "CSS"]),
    ]
    res = service.stage_import(db, "u1", src, [(e, [], []) for e in items])
    for r in res:
        service.confirm_entry(db, "u1", r["entry_id"])
    return service.list_entries(db, "u1")


def test_hybrid_retrieval_puts_relevant_first(db):
    entries = _vault(db)
    top = retrieve(JD, entries, "hybrid")[0][0]
    assert next(e for e in entries if e.id == top).title == "Smart Parking API"
    assert rrf([[(1, 0), (2, 0)], [(2, 0), (1, 0)]])  # fusion runs


def test_rule_audit_catches_fabrications(db):
    entries = _vault(db)
    by_id = {e.id: e for e in entries}
    e = entries[0]
    ok = Bullet(text="Built a REST API with FastAPI that cut lookup latency by 40%", entry_id=e.id,
                claims=[Claim(kind="tool", value="FastAPI", evidence_ids=[e.id])])
    assert rule_audit(ok, by_id).label == "supported"
    fake_tool = Bullet(text="Built a REST API with Kubernetes", entry_id=e.id)
    assert rule_audit(fake_tool, by_id).label == "unsupported"
    fake_num = Bullet(text="Cut lookup latency by 90% using Python", entry_id=e.id)
    a = rule_audit(fake_num, by_id)
    assert a.label == "unsupported" and "number" in a.flags
    strong = Bullet(text="Led the development of a REST API in Python", entry_id=e.id)
    assert rule_audit(strong, by_id).label == "exaggerated"
    assert rule_audit(Bullet(text="Built a thing in Python", entry_id=999), by_id).label == "unsupported"


def test_full_pipeline_removes_unsupported_and_lists_gaps(db, mock_llm):
    entries = _vault(db)
    pid = entries[0].id

    def handler(system, prompt):
        if "list its requirements" in system:
            return {"title": "Backend intern", "requirements": [
                {"text": "Python, FastAPI, Docker", "skills": ["python", "fastapi", "docker"], "priority": "must"},
                {"text": "Kubernetes", "skills": ["k8s"], "priority": "nice"}]}
        if "audit CV bullets" in system:
            n = prompt.count("BULLET ")
            return {"judgements": [{"label": "supported", "reason": ""}] * n}
        # writer: always includes one fabricated Kubernetes bullet unless asked to fix
        if "FIX THESE PROBLEMS" in prompt:
            return {"summary": "", "bullets": [{"text": "Built a REST API in Python with FastAPI", "entry_id": pid, "claims": []}]}
        return {"summary": "Backend developer", "bullets": [
            {"text": "Built a REST API in Python with FastAPI and Docker", "entry_id": pid, "claims": []},
            {"text": "Deployed services on Kubernetes", "entry_id": pid, "claims": []}]}

    mock_llm.handler = handler
    res = generate_cv(db, "u1", JD, entries, mode="full")
    texts = [b for s in res.sections for b in s["bullets"]]
    assert all("Kubernetes" not in t for t in texts)          # unsupported claim never reaches the CV
    assert "Kubernetes" in res.gaps                            # missing requirement goes to the gap list
    assert res.rounds >= 1 and res.sections[0]["entry_id"] == pid


def test_exports_open(db):
    cv = {"summary": "s", "verified_skills": ["Python"], "sections": [
        {"title": "Proj", "organisation": None, "role": "Dev", "start": "2023-01", "end": None, "bullets": ["Built X in Python"]}]}
    assert export.to_docx("Jane", cv)[:2] == b"PK"
    assert export.to_pdf("Jane", cv)[:4] == b"%PDF"
