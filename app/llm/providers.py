"""LLM providers. Each returns (text, tokens_in, tokens_out). All speak plain HTTPS via httpx."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Optional

import httpx

from ..config import settings


class ProviderError(RuntimeError):
    pass


@dataclass
class Completion:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0


class Provider:
    name = "base"
    model = ""

    def complete(self, system: str, prompt: str, json_mode: bool = True, temperature: float = 0.0) -> Completion:
        raise NotImplementedError


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, key: str | None = None, model: str | None = None):
        self.key = key or settings.gemini_api_key
        self.model = model or settings.gemini_model

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        if not self.key:
            raise ProviderError("GEMINI_API_KEY not set")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = httpx.post(url, params={"key": self.key}, json=body, timeout=60)
        if r.status_code != 200:
            raise ProviderError(f"gemini {r.status_code}: {r.text[:200]}")
        j = r.json()
        try:
            text = j["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            raise ProviderError(f"gemini bad response: {str(j)[:200]}") from e
        u = j.get("usageMetadata", {})
        return Completion(text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0))


class GroqProvider(Provider):
    name = "groq"

    def __init__(self, key: str | None = None, model: str | None = None):
        self.key = key or settings.groq_api_key
        self.model = model or settings.groq_model

    def complete(self, system, prompt, json_mode=True, temperature=0.0):
        if not self.key:
            raise ProviderError("GROQ_API_KEY not set")
        body = {
            "model": self.model,
            "temperature": temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions",
                       headers={"Authorization": f"Bearer {self.key}"}, json=body, timeout=60)
        if r.status_code != 200:
            raise ProviderError(f"groq {r.status_code}: {r.text[:200]}")
        j = r.json()
        u = j.get("usage", {})
        return Completion(j["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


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
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=180)
        except httpx.HTTPError as e:
            raise ProviderError(f"ollama unreachable: {e}") from e
        if r.status_code != 200:
            raise ProviderError(f"ollama {r.status_code}: {r.text[:200]}")
        j = r.json()
        return Completion(j["message"]["content"], j.get("prompt_eval_count", 0), j.get("eval_count", 0))


class MockProvider(Provider):
    """Deterministic stand-in used by unit tests and offline demos.

    `handler(system, prompt) -> str | dict` decides the reply. It is never used for reported
    evaluation numbers; those come from real providers.
    """
    name = "mock"
    model = "mock-1"

    def __init__(self, handler: Optional[Callable[[str, str], object]] = None):
        self.handler = handler or (lambda s, p: {})
        self.calls: list[tuple[str, str]] = []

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
