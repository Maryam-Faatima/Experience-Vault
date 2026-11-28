"""Comma-separated API keys: the next key takes over when one is rejected, rate limited or out of quota."""
import httpx
import pytest

from app import errors
from app.llm.providers import GroqProvider, GeminiProvider
from app.sync import readme


def _ok_groq():
    return httpx.Response(200, json={"choices": [{"message": {"content": '{"a": 1}'}}], "usage": {}},
                          request=httpx.Request("POST", "https://x"))


def _scripted(provider, outcomes):
    """outcomes: key -> 'ok' or an error code. Records the keys that were tried."""
    tried = []

    def fake(method, url, timeout=None, **kw):
        key = kw.get("headers", {}).get("Authorization", "").removeprefix("Bearer ") or kw.get("params", {}).get("key")
        tried.append(key)
        if outcomes[key] == "ok":
            return _ok_groq()
        raise errors.ProviderError(f"{outcomes[key]} on {key}", code=outcomes[key], source=provider.name, retry_after=30)
    provider._request = fake
    return tried


def test_second_key_takes_over_and_stays_current():
    p = GroqProvider(key="gsk_firstkey1111, gsk_secondkey2222", model="m")
    assert p.key_count == 2
    tried = _scripted(p, {"gsk_firstkey1111": "provider_quota_exhausted", "gsk_secondkey2222": "ok"})
    p.complete("s", "u")
    p.complete("s", "u")
    # first call: key 1 fails, key 2 answers; second call goes straight to key 2
    assert tried == ["gsk_firstkey1111", "gsk_secondkey2222", "gsk_secondkey2222"]


def test_all_keys_failing_lists_each_key_without_leaking_it():
    p = GroqProvider(key="gsk_aaaaaaaa1111,gsk_bbbbbbbb2222", model="m")
    _scripted(p, {"gsk_aaaaaaaa1111": "provider_auth_failed", "gsk_bbbbbbbb2222": "provider_rate_limited"})
    with pytest.raises(errors.ProviderError) as ei:
        p.complete("s", "u")
    e = ei.value
    assert "key 1 of 2 (...1111)" in e.message and "key 2 of 2 (...2222)" in e.message
    assert "gsk_aaaaaaaa1111" not in str(e.to_dict()).replace("on gsk_aaaaaaaa1111", "")
    assert e.code == "provider_quota_exhausted" and e.retry_after


def test_non_key_errors_do_not_rotate():
    p = GeminiProvider(key="AIzaFIRSTKEY0001,AIzaSECONDKEY002", model="m")
    tried = _scripted(p, {"AIzaFIRSTKEY0001": "provider_model_not_found", "AIzaSECONDKEY002": "ok"})
    with pytest.raises(errors.ProviderError) as ei:
        p.complete("s", "u")
    assert ei.value.code == "provider_model_not_found" and tried == ["AIzaFIRSTKEY0001"]


def test_single_key_behaves_as_before():
    p = GroqProvider(key="gsk_onlykey99999", model="m")
    _scripted(p, {"gsk_onlykey99999": "provider_auth_failed"})
    with pytest.raises(errors.ProviderError) as ei:
        p.complete("s", "u")
    assert ei.value.code == "provider_auth_failed" and "keys failed" not in ei.value.message


def test_readme_target_can_be_any_repository(db, monkeypatch):
    calls = []
    monkeypatch.setattr(readme.github, "get_file", lambda o, r, p="README.md", t=None: (calls.append((o, r)) or ("# Hi\n", "sha")))
    req = readme.propose_readme_diff(db, "u9", "eman-huda", [], repo="Experience-Vault")
    assert req.target == "eman-huda/Experience-Vault:README.md" and calls == [("eman-huda", "Experience-Vault")]
    assert readme.split_target(req.target) == ("eman-huda", "Experience-Vault", "README.md")
    assert readme.split_target("jane/jane:README.md") == ("jane", "jane", "README.md")
