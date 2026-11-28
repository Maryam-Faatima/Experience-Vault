"""LLM providers. Each returns a Completion and raises a precise ProviderError (see app/errors.py).

`check()` verifies the key and the model name WITHOUT generating text, so the health page does not
spend any of the free-tier quota.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import httpx

from .. import errors
from ..config import settings
from ..errors import ProviderError  # noqa: F401  (re-exported for older imports)


# Failures tied to ONE key: try the next key instead of giving up on the provider.
ROTATE_CODES = {"provider_auth_failed", "provider_quota_exhausted", "provider_rate_limited"}


def mask(key: str) -> str:
    return f"...{key[-4:]}" if len(key) > 8 else "..."


class KeyPool:
    """Several API keys for one provider, given comma separated in .env (KEY_A,KEY_B).

    The current key is used until it hits a key-specific failure (bad key, rate limit, quota). That key is then
    benched for a cooldown and the next key is tried at once. Keys are never logged or returned in full.
    """

    def __init__(self, raw: str):
        self.keys = [k.strip().strip('"').strip("'") for k in (raw or "").split(",") if k.strip()]
        self.idx = 0
        self._bench: dict[int, tuple[float, ProviderError]] = {}
        self._lock = threading.Lock()

    def __len__(self):
        return len(self.keys)

    def label(self, i: int) -> str:
        return f"key {i + 1} of {len(self.keys)} ({mask(self.keys[i])})" if len(self.keys) > 1 else "key"

    def available(self) -> list[int]:
        now = time.monotonic()
        with self._lock:
            order = [(self.idx + n) % len(self.keys) for n in range(len(self.keys))]
            return [i for i in order if self._bench.get(i, (0, None))[0] <= now]

    def bench(self, i: int, err: ProviderError):
        if err.code == "provider_rate_limited":
            cool = err.retry_after or settings.cooldown_rate_limit_s
        else:
            cool = settings.cooldown_auth_s
        with self._lock:
            self._bench[i] = (time.monotonic() + cool, err)
            if self.idx == i:
                self.idx = (i + 1) % len(self.keys)

    def promote(self, i: int):
        with self._lock:
            self.idx = i
            self._bench.pop(i, None)

    def benched(self) -> list[tuple[int, float, ProviderError]]:
        now = time.monotonic()
        with self._lock:
            return [(i, until - now, e) for i, (until, e) in self._bench.items() if until > now]


@dataclass
class Completion:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0


class Provider:
    name = "base"
    model = ""

    @property
    def configured(self) -> bool:
        return True

    def complete(self, system: str, prompt: str, json_mode: bool = True, temperature: float = 0.0) -> Completion:
        raise NotImplementedError

    def check(self) -> dict:
        """Cheap reachability, key and model check. Never raises."""
        return {"provider": self.name, "model": self.model, "ok": True, "code": "ok", "message": "ready"}

    @property
    def key_count(self) -> int:
        return 1

    # multi-key rotation ------------------------------------------------------------------------
    def _with_keys(self, pool: "KeyPool", fn):
        """Run fn(key), moving to the next key on key-specific failures. Raises once every key has failed."""
        if not pool.keys:
            raise errors.not_configured(self.name)
        failures: list[tuple[int, ProviderError]] = []
        for i in pool.available():
            try:
                out = fn(pool.keys[i])
                pool.promote(i)
                return out
            except ProviderError as e:
                if e.code not in ROTATE_CODES:
                    raise
                pool.bench(i, e)
                failures.append((i, e))
                if len(pool) == 1:
                    raise
        for i, left, e in pool.benched():  # include keys that were already cooling down
            if i not in {f[0] for f in failures}:
                e2 = ProviderError(e.message, code=e.code, source=self.name, retry_after=int(left) + 1, hint=e.hint)
                failures.append((i, e2))
        if len(pool) == 1 and failures:
            raise failures[0][1]
        codes = {e.code for _, e in failures}
        code = "provider_rate_limited" if codes == {"provider_rate_limited"} else (
            "provider_quota_exhausted" if "provider_quota_exhausted" in codes or "provider_rate_limited" in codes
            else "provider_auth_failed")
        retry = [e.retry_after for _, e in failures if e.retry_after]
        summary = "; ".join(f"{pool.label(i)}: {e.message}" for i, e in sorted(failures, key=lambda f: f[0]))
        raise ProviderError(f"all {len(pool)} {self.name} keys failed ({summary})", code=code,
                            status=429 if code != "provider_auth_failed" else 502, source=self.name,
                            retry_after=min(retry) if retry else None,
                            hint=failures[-1][1].hint if failures else "",
                            details={"keys": [{"key": pool.label(i), "code": e.code} for i, e in failures]})

    def _check_keys(self, pool: "KeyPool", check_one) -> dict:
        """Health check for every key; ok if at least one key works."""
        if not pool.keys:
            e = errors.not_configured(self.name)
            return {"provider": self.name, "model": self.model, "ok": False, "code": e.code,
                    "message": e.message, "hint": e.hint}
        results = []
        for i, k in enumerate(pool.keys):
            r = check_one(k)
            r["key"] = pool.label(i)
            results.append(r)
        good = [r for r in results if r["ok"]]
        base = dict(good[0] if good else results[0])
        base["ok"] = bool(good)
        if len(results) > 1:
            base["keys"] = [{"key": r["key"], "ok": r["ok"], "code": r["code"], "message": r["message"]} for r in results]
            base["message"] = (f"{len(good)} of {len(results)} keys working" + ("" if good else f": {results[0]['message']}"))
        return base

    # shared HTTP helper --------------------------------------------------------------------------
    def _request(self, method: str, url: str, timeout: float | None = None, **kw) -> httpx.Response:
        try:
            r = httpx.request(method, url, timeout=timeout or settings.provider_timeout_s, **kw)
        except httpx.HTTPError as e:
            raise errors.from_network(self.name, url, e) from e
        if r.status_code >= 400:
            raise errors.from_http(self.name, self.model, r.status_code, r.text, r.headers.get("retry-after"))
        return r

    def _check_via(self, method: str, url: str, **kw) -> dict:
        try:
            self._request(method, url, timeout=8, **kw)
            return {"provider": self.name, "model": self.model, "ok": True, "code": "ok",
                    "message": f"key accepted and model '{self.model}' is available"}
        except ProviderError as e:
            return {"provider": self.name, "model": self.model, "ok": False, "code": e.code,
                    "message": e.message, "hint": e.hint, "retry_after": e.retry_after}


class GeminiProvider(Provider):
    name = "gemini"
    base = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, key: str | None = None, model: str | None = None):
        self.pool = KeyPool(key if key is not None else settings.gemini_api_key)
        self.model = model or settings.gemini_model

    @property
    def configured(self) -> bool:
        return bool(self.pool.keys)

    @property
    def key_count(self) -> int:
        return max(1, len(self.pool))

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = self._with_keys(self.pool, lambda key: self._request(
            "POST", f"{self.base}/models/{self.model}:generateContent", params={"key": key}, json=body))
        j = r.json()
        try:
            text = j["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            reason = (j.get("promptFeedback") or {}).get("blockReason") or \
                     ((j.get("candidates") or [{}])[0].get("finishReason"))
            raise ProviderError(f"gemini returned no text ({reason or 'empty response'})", code="provider_empty_response",
                                source=self.name, hint="The model refused or produced nothing. Try again or rephrase the input.") from e
        u = j.get("usageMetadata", {})
        return Completion(text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0))

    def check(self) -> dict:
        return self._check_keys(self.pool, lambda key: self._check_via(
            "GET", f"{self.base}/models/{self.model}", params={"key": key}))


class GroqProvider(Provider):
    name = "groq"
    base = "https://api.groq.com/openai/v1"

    def __init__(self, key: str | None = None, model: str | None = None):
        self.pool = KeyPool(key if key is not None else settings.groq_api_key)
        self.model = model or settings.groq_model

    @property
    def configured(self) -> bool:
        return bool(self.pool.keys)

    @property
    def key_count(self) -> int:
        return max(1, len(self.pool))

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        body = {
            "model": self.model,
            "temperature": temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        def call(b):
            return self._with_keys(self.pool, lambda key: self._request(
                "POST", f"{self.base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=b))

        try:
            r = call(body)
        except ProviderError as e:
            if e.code != "provider_bad_request" or not json_mode:
                raise
            # gpt-oss on Groq sometimes answers HTTP 400 (json_validate_failed) on a request that is fine:
            # retry once, then once more without JSON mode (the prompt already asks for JSON).
            try:
                r = call(body)
            except ProviderError as e2:
                if e2.code != "provider_bad_request":
                    raise
                r = call({k: v for k, v in body.items() if k != "response_format"})
        j = r.json()
        u = j.get("usage", {})
        return Completion(j["choices"][0]["message"]["content"] or "", u.get("prompt_tokens", 0),
                          u.get("completion_tokens", 0))

    def check(self) -> dict:
        return self._check_keys(self.pool, lambda key: self._check_via(
            "GET", f"{self.base}/models/{self.model}", headers={"Authorization": f"Bearer {key}"}))


class OllamaProvider(Provider):
    name = "ollama"

    def __init__(self, url: str | None = None, model: str | None = None):
        self.url = (url or settings.ollama_url).rstrip("/")
        self.model = model or settings.ollama_model

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        body = {
            "model": self.model, "stream": False,
            "options": {"temperature": temperature},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if json_mode:
            body["format"] = "json"
        r = self._request("POST", f"{self.url}/api/chat", json=body, timeout=max(180, settings.provider_timeout_s))
        j = r.json()
        return Completion(j["message"]["content"], j.get("prompt_eval_count", 0), j.get("eval_count", 0))

    def check(self) -> dict:
        try:
            r = self._request("GET", f"{self.url}/api/tags", timeout=5)
        except ProviderError as e:
            return {"provider": self.name, "model": self.model, "ok": False, "code": e.code,
                    "message": e.message, "hint": e.hint}
        names = [m.get("name", "") for m in r.json().get("models", [])]
        if not any(n == self.model or n.split(":")[0] == self.model for n in names):
            return {"provider": self.name, "model": self.model, "ok": False, "code": "provider_model_not_found",
                    "message": f"ollama is running but model '{self.model}' is not pulled",
                    "hint": f"Run: ollama pull {self.model}"}
        return {"provider": self.name, "model": self.model, "ok": True, "code": "ok", "message": "model loaded"}


class MockProvider(Provider):
    """Deterministic stand-in used by unit tests and offline demos.

    `handler(system, prompt) -> str | dict` decides the reply. It may also raise a ProviderError to
    simulate an outage. It is never used for reported evaluation numbers.
    """
    name = "mock"
    model = "mock-1"

    def __init__(self, handler: Optional[Callable[[str, str], object]] = None, name: str = "mock"):
        self.handler = handler or (lambda s, p: {})
        self.calls: list[tuple[str, str]] = []
        self.name = name

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        self.calls.append((system, prompt))
        out = self.handler(system, prompt)
        text = out if isinstance(out, str) else json.dumps(out)
        return Completion(text, len(prompt) // 4, len(text) // 4)


def build_provider(name: str) -> Provider:
    name = name.lower()
    if name == "gemini":
        return GeminiProvider()
    if name == "groq":
        return GroqProvider()
    if name == "ollama":
        return OllamaProvider()
    if name == "mock":
        return MockProvider()
    raise ValueError(f"unknown provider {name}")
