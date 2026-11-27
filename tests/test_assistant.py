import json

from fastapi.testclient import TestClient

from app.api import app

CV = "Smart Parking API\nBuilt a REST API in Python with FastAPI for a parking startup. Jan 2023 - Jun 2023\n"
H = {"X-User-Id": "asst"}


def _seed(c, mock_llm):
    mock_llm.handler = lambda s, p: {"entries": [{"title": "Smart Parking API", "kind": "project", "start": "2023-01",
                                                  "end": "2023-06", "tech_stack": ["Python", "FastAPI"],
                                                  "description": "REST API for parking", "span": "Built a REST API"}]}
    eid = c.post("/import/text", json={"text": CV, "kind": "cv"}, headers=H).json()["entries"][0]["entry_id"]
    c.post(f"/entries/{eid}/confirm", headers=H)
    return eid


def test_rag_answer_in_one_call_with_valid_citation(db, mock_llm):
    c = TestClient(app)
    eid = _seed(c, mock_llm)
    mock_llm.handler = lambda s, p: {"action": "answer", "answer": "You built a FastAPI service.", "citations": [eid]}
    r = c.post("/assistant/chat", json={"message": "What have I built with FastAPI?"}, headers=H).json()
    assert r["model_calls"] == 1 and r["grounded"]
    assert r["citations"] == [{"entry_id": eid, "title": "Smart Parking API"}]


def test_tool_call_then_answer_and_invented_ids_removed(db, mock_llm):
    c = TestClient(app)
    eid = _seed(c, mock_llm)
    replies = iter([{"action": "tool", "tool": "skill_gaps", "args": {"job_description": "Python and Docker"}},
                    {"action": "answer", "answer": "Python is shown, Docker is missing.", "citations": [eid, 9999]}])
    seen_prompts = []

    def handler(s, p):
        seen_prompts.append(p)
        return next(replies)
    mock_llm.handler = handler
    r = c.post("/assistant/chat", json={"message": "Do I fit a Python and Docker job?"}, headers=H).json()
    assert [s["tool"] for s in r["steps"]] == ["search_vault", "skill_gaps"]
    assert "Docker" in json.dumps(seen_prompts[1])
    assert [x["entry_id"] for x in r["citations"]] == [eid]
    assert r["grounded"] is False and r["note"]


def test_empty_vault_needs_no_model(db, mock_llm):
    c = TestClient(app)
    r = c.post("/assistant/chat", json={"message": "hi"}, headers={"X-User-Id": "nobody"}).json()
    assert r["model_calls"] == 0 and not mock_llm.calls


def test_reimport_skips_the_model(db, mock_llm):
    c = TestClient(app)
    _seed(c, mock_llm)
    n = len(mock_llm.calls)
    r = c.post("/import/text", json={"text": CV, "kind": "cv"}, headers=H).json()
    assert r["skipped"] and len(mock_llm.calls) == n
