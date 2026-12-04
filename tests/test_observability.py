"""Every model call is logged with the version of the prompt that produced it; /observability reports p50/p95 etc."""
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api import app
from app.db import UsageLog, session
from app.llm.router import LLMRouter, prompt_version
from app.llm.guard import current_user


class Out(BaseModel):
    x: int


class Fake:
    name, model, configured, key_count = "fake", "m", True, 1
    def complete(self, system, prompt, json_mode=True):
        from types import SimpleNamespace as S
        return S(text='{"x": 1}', tokens_in=10, tokens_out=5)


def test_prompt_version_changes_with_prompt_text():
    assert prompt_version("t", "a") == prompt_version("t", "a")
    assert prompt_version("t", "a") != prompt_version("t", "b")
    assert prompt_version("t", "a").startswith("t@")


def test_calls_are_logged_with_prompt_version_and_reported(db):
    current_user.set("o1")
    r = LLMRouter(Fake(), use_cache=False)
    r.complete_json("demo", "system v1", "hi", Out)
    r.complete_json("demo", "system v2", "hi", Out)
    with session() as s:
        vs = {u.prompt_version for u in s.query(UsageLog).filter_by(user_id="o1")}
    assert vs == {prompt_version("demo", "system v1"), prompt_version("demo", "system v2")}
    body = TestClient(app).get("/observability", headers={"X-User-Id": "o1"}).json()
    assert set(body["by_prompt_version"]) == vs
    g = body["by_prompt_version"][prompt_version("demo", "system v1")]
    assert g["calls"] == 1 and g["failure_rate"] == 0 and g["p50_latency_s"] is not None and g["p95_latency_s"] is not None
    assert body["overall"]["calls"] == 2
