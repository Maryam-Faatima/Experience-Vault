import pytest

from app.schemas import ExtractedEntry
from app.security import get_token, store_token
from app.sync import github, readme, tools
from app.vault import service


def _vault(db):
    src = service.add_source(db, "u1", "repo", "r", "x")
    res = service.stage_import(db, "u1", src, [(ExtractedEntry(
        title="Smart Parking API", kind="project", start="2023-01", end="2023-06", url="https://github.com/jane/parking",
        description="REST API for parking lots", tech_stack=["Python", "FastAPI"], impact=["Cut latency by 40%"]), [], [])])
    service.confirm_entry(db, "u1", res[0]["entry_id"])
    return service.list_entries(db, "u1", "confirmed")


class FakeGH:
    def __init__(self, content="# Hi\n"):
        self.content, self.sha, self.puts = content, "s1", []

    def get_file(self, owner, repo, path="README.md", token=None):
        return self.content, self.sha

    def put_file(self, owner, repo, content, sha, message, path="README.md", token=None):
        assert sha == self.sha
        self.puts.append(content)
        self.content, self.sha = content, "s2"
        return {"commit": {"sha": "abc"}}


@pytest.fixture()
def gh(monkeypatch):
    f = FakeGH()
    monkeypatch.setattr(github, "get_file", f.get_file)
    monkeypatch.setattr(github, "put_file", f.put_file)
    return f


def test_no_push_without_approval(db, gh):
    entries = _vault(db)
    req = readme.propose_readme_diff(db, "u1", "jane", entries)
    assert "+- **[Smart Parking API]" in req.diff
    with pytest.raises(readme.ApprovalRequired):
        readme.push_readme(db, "u1", req.id)
    assert gh.puts == []
    readme.decide(db, "u1", req.id, False)
    with pytest.raises(readme.ApprovalRequired):
        readme.push_readme(db, "u1", req.id)


def test_approved_push_and_audit(db, gh):
    entries = _vault(db)
    req = readme.propose_readme_diff(db, "u1", "jane", entries)
    readme.decide(db, "u1", req.id, True)
    readme.push_readme(db, "u1", req.id)
    assert len(gh.puts) == 1 and readme.START in gh.puts[0]
    from app.db import AuditEvent
    acts = [a.action for a in db.query(AuditEvent).filter_by(user_id="u1")]
    assert "approval_requested" in acts and "approval_approved" in acts and "readme_pushed" in acts


def test_push_blocked_if_remote_changed(db, gh):
    entries = _vault(db)
    req = readme.propose_readme_diff(db, "u1", "jane", entries)
    readme.decide(db, "u1", req.id, True)
    gh.content = "# Someone edited this\n"
    with pytest.raises(readme.ApprovalRequired):
        readme.push_readme(db, "u1", req.id)


def test_section_replaced_not_duplicated(db, gh):
    entries = _vault(db)
    once = readme.merge_section("# Hi\n", readme.build_section(entries))
    twice = readme.merge_section(once, readme.build_section(entries))
    assert once == twice


def test_planner_cannot_run_high_risk_tool(db, mock_llm, gh):
    entries = _vault(db)
    ctx = {"db": db, "user_id": "u1"}
    mock_llm.handler = lambda s, p: {"tool": "push_readme", "args": {"request_id": 1}, "reason": "push"}
    out = tools.plan_and_run(ctx, "push my readme now")
    assert out["ok"] is False and out["needs_approval"] is True and gh.puts == []
    mock_llm.handler = lambda s, p: {"tool": "propose_readme_diff", "args": {"owner": "jane"}, "reason": ""}
    out = tools.plan_and_run(ctx, "update my profile readme")
    assert out["ok"] and out["result"]["status"] == "pending"


def test_token_is_encrypted_at_rest(db):
    store_token(db, "u1", "github", "ghp_secret123", "contents:write on jane/jane")
    from app.db import UserToken
    raw = db.query(UserToken).first().token_enc
    assert "ghp_secret123" not in raw
    assert get_token(db, "u1", "github") == "ghp_secret123"
