from app.ingest.extract import check_impact, extract_entries, regex_extract
from app.schemas import ExtractedEntry
from app.vault import service
from app.vault.dedup import field_conflicts, find_matches, match_one

CV = """[page 1]
Jane Dev jane@example.com +92 300 1234567

Smart Parking API
Built a REST API in Python with FastAPI and PostgreSQL, Docker. Jan 2023 - Jun 2023
Reduced lookup latency by 40% with caching.

ML Intern at Acme
Worked on NLP pipelines using PyTorch. Jun 2024 - Aug 2024
"""


def test_regex_baseline_finds_blocks():
    es = regex_extract(CV)
    titles = [e.title for e in es]
    assert any("Smart Parking" in t for t in titles)
    sp = next(e for e in es if "Smart Parking" in e.title)
    assert sp.start == "2023-01" and sp.end == "2023-06"
    assert "FastAPI" in sp.tech_stack


def test_llm_extraction_validates_and_flags(db, mock_llm):
    mock_llm.handler = lambda s, p: {"entries": [{
        "title": "Smart Parking API", "kind": "project", "start": "2023-01", "end": "2023-06",
        "tech_stack": ["py", "fastapi"], "impact": ["Reduced lookup latency by 40%", "Served 10,000 users"],
        "description": "REST API", "span": "Built a REST API"}]}
    out = extract_entries(CV)
    e, miss, rejected = out[0]
    assert e.tech_stack == ["Python", "FastAPI"]
    assert e.impact == ["Reduced lookup latency by 40%"]          # 10,000 is not in the source
    assert rejected == ["Served 10,000 users"]
    assert "role" in miss


def test_prompt_redacts_contacts(db, mock_llm):
    mock_llm.handler = lambda s, p: {"entries": []}
    extract_entries(CV)
    assert "jane@example.com" not in mock_llm.calls[0][1]
    assert "1234567" not in mock_llm.calls[0][1]


def test_invalid_output_retries_then_fails(db, mock_llm):
    from app.llm.router import LLMError
    import pytest
    mock_llm.handler = lambda s, p: {"entries": [{"title": "x"}]}   # too short
    with pytest.raises(LLMError):
        extract_entries(CV)
    assert len(mock_llm.calls) == 2    # original + one repair attempt


def _mk(title, **kw):
    base = dict(title=title, kind="project", description="", tech_stack=[])
    base.update(kw)
    return ExtractedEntry(**base)


def test_exact_key_merge_and_conflict_flow(db, mock_llm):
    mock_llm.handler = lambda s, p: {"label": "same", "conflicting_fields": [], "reason": ""}
    src = service.add_source(db, "u1", "cv", "cv.pdf", CV)
    r1 = service.stage_import(db, "u1", src, [(_mk("Smart Parking API", start="2023-01", end="2023-06",
                                                  description="REST API in Python", tech_stack=["Python"]), [], [])])
    service.confirm_entry(db, "u1", r1[0]["entry_id"])
    # same project from GitHub with a different start date and extra tech
    src2 = service.add_source(db, "u1", "repo", "repo", "README")
    r2 = service.stage_import(db, "u1", src2, [(_mk("smart parking api", start="2023-02", end="2023-06",
                                                   tech_stack=["Docker"]), [], [])])
    assert r2[0]["status"] == "conflict" and r2[0]["conflicts"] == ["start"]
    keep = service.merge(db, "u1", r1[0]["entry_id"], r2[0]["entry_id"], {"start": "a"})
    assert keep.start == "2023-01"
    assert set(keep.tech_stack) == {"Python", "Docker"}
    assert len(service.list_entries(db, "u1")) == 1


def test_identical_url_auto_merges(db, mock_llm):
    src = service.add_source(db, "u1", "repo", "r", "x")
    a = service.stage_import(db, "u1", src, [(_mk("Alpha tool", url="https://github.com/u/alpha"), [], [])])
    service.confirm_entry(db, "u1", a[0]["entry_id"])
    b = service.stage_import(db, "u1", src, [(_mk("Alpha", url="https://github.com/u/alpha/"), [], [])])
    assert b[0]["status"] == "merged"
    assert len(service.list_entries(db, "u1")) == 1


def test_different_entries_are_not_matched(db, mock_llm):
    a = _mk("Smart Parking API", description="REST API for parking in Python")
    b = _mk("Image restoration autoencoder", description="Denoising CNN autoencoder trained on CelebA")
    assert match_one(a, b).label == "different"


def test_field_conflicts_ignores_case():
    a = _mk("Alpha project", role="Lead")
    b = _mk("Alpha project", role="lead")
    assert field_conflicts(a, b) == []


def test_delete_all_data(db):
    src = service.add_source(db, "u9", "text", "t", "hello")
    service.stage_import(db, "u9", src, [(_mk("Some project"), [], [])])
    service.delete_all_data(db, "u9")
    assert service.list_entries(db, "u9") == []
