"""The API-budget layer: cache, fallback, circuit breaker, retries, budget, and clear combined errors."""
import pytest
from pydantic import BaseModel

from app import errors
from app.config import settings
from app.llm.guard import CircuitBreaker, RateLimiter, current_user
from app.llm.providers import MockProvider
from app.llm.router import LLMError, LLMRouter


class Out(BaseModel):
    answer: str


def _router(primary, fallback=None, **kw):
    return LLMRouter(primary, fallback, limiter=RateLimiter(rpm={}), breaker=CircuitBreaker(), backoff_s=0, **kw)


def _fail(code, status=502, retry_after=None):
    def h(s, p):
        raise errors.ProviderError(f"simulated {code}", code=code, status=status, retry_after=retry_after,
                                   source="mock", hint=f"fix {code}")
    return h


def test_cache_prevents_second_api_call(db):
    p = MockProvider(lambda s, q: {"answer": "x"})
    r = _router(p, use_cache=True)
    assert r.complete_json("t", "sys", "same prompt", Out).answer == "x"
    assert r.complete_json("t", "sys", "same prompt", Out).answer == "x"
    assert len(p.calls) == 1
    r.complete_json("t", "sys", "different prompt", Out)
    assert len(p.calls) == 2


def test_fallback_and_circuit_breaker_skip_a_broken_key(db):
    bad = MockProvider(_fail("provider_auth_failed"), name="primary")
    good = MockProvider(lambda s, q: {"answer": "from fallback"}, name="backup")
    r = _router(bad, good, use_cache=False)
    assert r.complete_json("t", "s", "p1", Out).answer == "from fallback"
    assert len(bad.calls) == 1
    # the primary's circuit is now open: the next call goes straight to the fallback
    r.complete_json("t", "s", "p2", Out)
    assert len(bad.calls) == 1 and len(good.calls) == 2


def test_transient_rate_limit_is_retried(db):
    state = {"n": 0}

    def flaky(s, q):
        state["n"] += 1
        if state["n"] == 1:
            raise errors.ProviderError("slow down", code="provider_rate_limited", status=429, retry_after=0, source="mock")
        return {"answer": "ok"}
    r = _router(MockProvider(flaky), use_cache=False)
    assert r.complete_json("t", "s", "p", Out).answer == "ok"
    assert state["n"] == 2


def test_combined_error_explains_every_provider(db):
    a = MockProvider(_fail("provider_model_not_found"), name="groq")
    b = MockProvider(_fail("provider_auth_failed"), name="gemini")
    r = _router(a, b, use_cache=False)
    with pytest.raises(LLMError) as ei:
        r.complete_json("t", "s", "p", Out)
    e = ei.value
    assert e.code == "llm_unavailable"
    assert "groq" in e.message and "gemini" in e.message
    assert [x["code"] for x in e.details["attempts"]] == ["provider_model_not_found", "provider_auth_failed"]
    assert e.hint


def test_rate_limited_everywhere_is_reported_as_429(db):
    r = _router(MockProvider(_fail("provider_quota_exhausted", 429)), use_cache=False)
    with pytest.raises(LLMError) as ei:
        r.complete_json("t", "s", "p", Out)
    assert ei.value.status == 429 and ei.value.code == "llm_rate_limited"


def test_invalid_output_is_repaired_once(db):
    replies = iter(['{"wrong": 1}', '{"answer": "fixed"}'])
    p = MockProvider(lambda s, q: next(replies))
    assert _router(p, use_cache=False).complete_json("t", "s", "p", Out).answer == "fixed"
    assert "previous answer was invalid" in p.calls[1][1]


def test_daily_budget(db):
    old = settings.daily_llm_calls_per_user
    settings.daily_llm_calls_per_user = 2
    tok = current_user.set("budget-user")
    try:
        r = _router(MockProvider(lambda s, q: {"answer": "a"}), use_cache=False)
        r.complete_json("t", "s", "1", Out)
        r.complete_json("t", "s", "2", Out)
        with pytest.raises(LLMError) as ei:
            r.complete_json("t", "s", "3", Out)
        assert ei.value.code == "daily_budget_exceeded" and ei.value.status == 429
    finally:
        settings.daily_llm_calls_per_user = old
        current_user.reset(tok)


def test_network_errors_say_why():
    import httpx
    dns = errors.from_network("groq", "https://api.groq.com/x", httpx.ConnectError("[Errno -3] Temporary failure in name resolution"))
    assert dns.code == "provider_unreachable" and "DNS" in dns.message
    refused = errors.from_network("ollama", "http://localhost:11434/api/chat", httpx.ConnectError("Connection refused"))
    assert "refused" in refused.message and "ollama serve" in refused.hint
    slow = errors.from_network("gemini", "https://generativelanguage.googleapis.com", httpx.ReadTimeout("t"))
    assert slow.code == "provider_timeout"


def test_http_errors_are_classified():
    assert errors.from_http("gemini", "m", 401, '{"error":{"message":"API key not valid"}}').code == "provider_auth_failed"
    nf = errors.from_http("groq", "llama-x", 404, '{"error":{"message":"model not found"}}')
    assert nf.code == "provider_model_not_found" and "GROQ_MODEL" in nf.hint
    q = errors.from_http("gemini", "m", 429, '{"error":{"status":"RESOURCE_EXHAUSTED","message":"quota"}}')
    assert q.code == "provider_quota_exhausted"
    rl = errors.from_http("groq", "m", 429, '{"error":{"message":"rate limit"}}', "7")
    assert rl.code == "provider_rate_limited" and rl.retry_after == 7
