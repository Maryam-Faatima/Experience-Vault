"""Contact profile, and the CV sections that are copied from the vault (education, certificates, skills)."""
import io

import fitz  # PyMuPDF
from fastapi.testclient import TestClient

from app.api import app
from app.schemas import ExtractedEntry
from app.tailor import export
from app.tailor.writer import generate_cv
from app.vault import service


def _vault(db):
    src = service.add_source(db, "u9", "cv", "cv", "x")
    items = [
        ExtractedEntry(title="Frontend Intern", kind="work", role="Frontend Developer", organisation="RISETech",
                       start="2025-06", end="2025-08", description="React work", tech_stack=["React", "JavaScript"]),
        ExtractedEntry(title="BS Computer Science", kind="education", organisation="FAST NUCES", start="2023",
                       end="2027", description="Degree", tech_stack=[]),
        ExtractedEntry(title="AI Engineer for Developers Associate", kind="certificate", organisation="DataCamp",
                       start="2026-09", description="Certification", tech_stack=["Python"]),
    ]
    for r in service.stage_import(db, "u9", src, [(e, [], []) for e in items]):
        service.confirm_entry(db, "u9", r["entry_id"])
    return service.list_entries(db, "u9")


def test_education_and_certificates_are_copied_not_rewritten(db, mock_llm):
    entries = _vault(db)
    work_id = next(e.id for e in entries if e.kind == "work")

    def handler(system, prompt):
        if "list its requirements" in system:
            return {"title": "", "requirements": [{"text": "React", "skills": ["react"], "priority": "must"}]}
        if "audit CV bullets" in system:
            return {"judgements": [{"label": "supported", "reason": ""}] * prompt.count("BULLET ")}
        # the writer must never be shown education or certificate records
        assert "BS Computer Science" not in prompt and "DataCamp" not in prompt
        return {"summary": "", "bullets": [{"text": "Built React pages for the web app", "entry_id": work_id, "claims": []}]}

    mock_llm.handler = handler
    res = generate_cv(db, "u9", "React frontend intern", entries, mode="full")
    assert [e["title"] for e in res.education] == ["BS Computer Science"]
    assert [e["title"] for e in res.certificates] == ["AI Engineer for Developers Associate"]
    assert res.sections[0]["kind"] == "work"
    assert res.skills[0] == "React" and "Python" in res.skills      # job skills first, then the rest
    assert all(s["entry_id"] == work_id for s in res.sections)


def test_vault_with_only_education_does_not_call_the_writer(db, mock_llm):
    src = service.add_source(db, "u8", "cv", "cv", "x")
    e = ExtractedEntry(title="BS Computer Science", kind="education", organisation="FAST", start="2023")
    for r in service.stage_import(db, "u8", src, [(e, [], [])]):
        service.confirm_entry(db, "u8", r["entry_id"])

    def handler(system, prompt):
        if "list its requirements" in system:
            return {"title": "", "requirements": []}
        raise AssertionError("the writer must not run without work or project entries")

    mock_llm.handler = handler
    res = generate_cv(db, "u8", "Any job advert text", service.list_entries(db, "u8"), mode="full")
    assert res.sections == [] and len(res.education) == 1


def test_export_has_every_section_and_the_contact_line():
    cv = {"summary": "Frontend developer.", "skills": ["React", "Python"], "sections": [
        {"kind": "work", "title": "Frontend Intern", "organisation": "RISETech", "role": "Dev", "start": "2025-06",
         "end": "2025-08", "bullets": ["Built React pages"]},
        {"kind": "project", "title": "Vault", "organisation": None, "role": None, "start": "2026", "end": None,
         "bullets": ["Built an app"]}],
        "education": [{"title": "BS Computer Science", "organisation": "FAST NUCES", "start": "2023", "end": "2027"}],
        "certificates": [{"title": "AI Engineer", "organisation": "DataCamp", "start": "2026-09", "end": None}]}
    profile = {"email": "iman@example.com", "phone": "+92 300 1", "city": "Islamabad", "github": "github.com/iman"}
    text = "".join(p.get_text() for p in fitz.open(stream=export.to_pdf("Iman Suleman", cv, profile), filetype="pdf"))
    for needle in ("Iman Suleman", "iman@example.com", "Islamabad", "Skills", "Experience", "Projects", "Education",
                   "Certificates", "BS Computer Science", "DataCamp", "Built React pages"):
        assert needle in text, needle
    import docx
    doc = docx.Document(io.BytesIO(export.to_docx("Iman Suleman", cv, profile)))
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "iman@example.com" in body and "Education" in body and "Certificates" in body


def test_old_saved_cv_without_new_keys_still_exports():
    old = {"summary": "s", "verified_skills": ["Python"], "sections": [
        {"title": "Proj", "organisation": None, "role": "Dev", "start": "2023-01", "end": None, "bullets": ["Built X"]}]}
    assert export.to_pdf("Jane", old)[:4] == b"%PDF" and export.to_docx("Jane", old)[:2] == b"PK"


def test_profile_round_trip_and_name_on_export(db):
    c = TestClient(app)
    tok = c.post("/auth/signup", json={"email": "p@example.com", "password": "longenough1", "name": "P Test"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    first = c.get("/profile", headers=h).json()
    assert first["email"] == "p@example.com" and first["full_name"] == "P Test"       # prefilled from the account
    saved = c.put("/profile", json={"full_name": "Iman Suleman", "phone": "+92 300 1", "city": "Islamabad"}, headers=h)
    assert saved.status_code == 200 and saved.json()["city"] == "Islamabad"
    assert c.get("/profile", headers=h).json()["phone"] == "+92 300 1"
    assert c.put("/profile", json={"email": "not-an-email"}, headers=h).status_code == 422
    # another account never sees it
    tok2 = c.post("/auth/signup", json={"email": "q@example.com", "password": "longenough1"}).json()["token"]
    assert c.get("/profile", headers={"Authorization": f"Bearer {tok2}"}).json()["phone"] == ""
