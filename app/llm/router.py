"""Model router: schema-validated JSON calls with retry, fallback and a usage log.

Policy (Section V of the proposal): invalid output is returned once to the model with the validation
error; if it is still invalid the call goes to the fallback provider; if that fails too the error is
raised so the caller can queue the item for the user. Invalid values are never silently repaired.
"""
from __future__ import annotations

import json
import re
import time
from typing import Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from ..config import settings
from ..db import UsageLog, session
from .providers import Provider, ProviderError, build_provider

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


class LLMRouter:
    def __init__(self, primary: Provider, fallback: Optional[Provider] = None, log_usage: bool = True):
        self.primary = primary
        self.fallback = fallback
        self.log_usage = log_usage

    def _log(self, task, prov, latency, cin, cout, ok, fb):
        if not self.log_usage:
            return
        cost = cin / 1e6 * settings.price_in + cout / 1e6 * settings.price_out
        try:
            with session() as db:
                db.add(UsageLog(task=task, provider=prov.name, model=prov.model, latency_s=latency,
                                tokens_in=cin, tokens_out=cout, cost_usd=cost, ok=ok, fallback_used=fb))
                db.commit()
        except Exception:  # never let usage logging (e.g. a busy SQLite file) break the actual request
            pass

    def _try(self, prov: Provider, task: str, system: str, prompt: str, schema: Type[T], fb: bool) -> T:
        err = ""
        cur_prompt = prompt
        for attempt in range(2):  # original + one repair attempt with the validation error
            t0 = time.time()
            try:
                c = prov.complete(system, cur_prompt, json_mode=True)
            except ProviderError as e:
                self._log(task, prov, time.time() - t0, 0, 0, False, fb)
                raise
            try:
                data = _extract_json(c.text)
                obj = schema.model_validate(data)
                self._log(task, prov, time.time() - t0, c.tokens_in, c.tokens_out, True, fb)
                return obj
            except (json.JSONDecodeError, ValidationError) as e:
                err = str(e)[:600]
                self._log(task, prov, time.time() - t0, c.tokens_in, c.tokens_out, False, fb)
                cur_prompt = (f"{prompt}\n\nYour previous answer was invalid: {err}\n"
                              f"Return only valid JSON matching the requested schema.")
        raise LLMError(f"{prov.name}: invalid output after retry: {err}")

    def complete_json(self, task: str, system: str, prompt: str, schema: Type[T]) -> T:
        try:
            return self._try(self.primary, task, system, prompt, schema, False)
        except (ProviderError, LLMError) as first:
            if self.fallback is None:
                raise LLMError(str(first)) from first
            try:
                return self._try(self.fallback, task, system, prompt, schema, True)
            except (ProviderError, LLMError) as second:
                raise LLMError(f"primary failed ({first}); fallback failed ({second})") from second


_router: Optional[LLMRouter] = None


def get_router() -> LLMRouter:
    global _router
    if _router is None:
        fb = build_provider(settings.llm_fallback) if settings.llm_fallback and settings.llm_fallback != settings.llm_primary else None
        _router = LLMRouter(build_provider(settings.llm_primary), fb)
    return _router


def set_router(r: Optional[LLMRouter]):
    global _router
    _router = r
