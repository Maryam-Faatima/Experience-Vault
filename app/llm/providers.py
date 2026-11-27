"""LLM providers. Each returns a Completion and raises a precise ProviderError (see app/errors.py).

`check()` verifies the key and the model name WITHOUT generating text, so the health page does not
spend any of the free-tier quota.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Optional

import httpx

from .. import errors
from ..config import settings
from ..errors import ProviderError  # noqa: F401  (re-exported for older imports)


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
        if not self.configured:
            e = errors.not_configured(self.name)
            return {"provider": self.name, "model": self.model, "ok": False, "code": e.code,
                    "message": e.message, "hint": e.hint}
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
        self.key = key if key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model

    @property
    def configured(self) -> bool:
        return bool(self.key)

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        if not self.key:
            raise errors.not_configured(self.name)
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = self._request("POST", f"{self.base}/models/{self.model}:generateContent",
                          params={"key": self.key}, json=body)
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
        return self._check_via("GET", f"{self.base}/models/{self.model}", params={"key": self.key})


class GroqProvider(Provider):
    name = "groq"
    base = "https://api.groq.com/openai/v1"

    def __init__(self, key: str | None = None, model: str | None = None):
        self.key = key if key is not None else settings.groq_api_key
        self.model = model or settings.groq_model

    @property
    def configured(self) -> bool:
        return bool(self.key)

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        if not self.key:
            raise errors.not_configured(self.name)
        body = {
            "model": self.model,
            "temperature": temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = self._request("POST", f"{self.base}/chat/completions",
                          headers={"Authorization": f"Bearer {self.key}"}, json=body)
        j = r.json()
        u = j.get("usage", {})
        return Completion(j["choices"][0]["message"]["content"] or "", u.get("prompt_tokens", 0),
                          u.get("completion_tokens", 0))

    def check(self) -> dict:
        return self._check_via("GET", f"{self.base}/models/{self.model}",
                               headers={"Authorization": f"Bearer {self.key}"})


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
