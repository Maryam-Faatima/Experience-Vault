"""Model router: every LLM call in the app goes through `complete_json`.

Order of operations for one call (cheapest first, so the API is only used when it must be):

  1. trim      prompt is capped at MAX_PROMPT_CHARS
  2. cache     identical (task, schema, system, prompt) already answered -> return it, no API call
  3. budget    the user still has live calls left today
  4. for each provider in [primary, fallback]:
       skip if not configured or its circuit is open (recent auth/quota/rate-limit failure)
       wait for the local rate limiter
       call; on a retryable error (429, 5xx, timeout) back off once and retry
       on invalid JSON, send the validation error back once ("repair") and retry
       on a repeating failure, open the circuit so the next requests skip this provider
  5. if nothing answered, raise LLMError that lists exactly why EACH provider failed

Invalid values are never silently repaired; schema-valid answers are cached.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from .. import errors
from ..config import settings
from ..db import LLMCacheEntry, UsageLog, session, utcnow
from .guard import CircuitBreaker, RateLimiter, check_budget, current_user
from .providers import Provider, ProviderError, build_provider

T = TypeVar("T", bound=BaseModel)


class LLMError(errors.AppError):
    """No provider produced a valid answer. Carries one entry per provider explaining why."""
    status = 502
    code = "llm_unavailable"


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


def prompt_version(task: str, system: str) -> str:
    """Version id of a prompt: the task name plus a short hash of its system prompt. Editing a prompt changes the id
    automatically, so every logged call can be traced to the exact prompt text that produced it."""
    return f"{task}@{hashlib.sha256(system.encode('utf-8', 'ignore')).hexdigest()[:8]}"


def cache_key(task: str, schema: Type[BaseModel], system: str, prompt: str) -> str:
    schema_sig = json.dumps(schema.model_json_schema(), sort_keys=True)
    h = hashlib.sha256()
    for part in (task, schema.__name__, schema_sig, system, prompt):
        h.update(part.encode("utf-8", "ignore"))
        h.update(b"\x00")
    return h.hexdigest()


class LLMRouter:
    def __init__(self, primary: Provider, fallback: Optional[Provider] = None, log_usage: bool = True,
                 use_cache: Optional[bool] = None, limiter: Optional[RateLimiter] = None,
                 breaker: Optional[CircuitBreaker] = None, backoff_s: float = 2.0):
        self.primary = primary
        self.fallback = fallback
        self.log_usage = log_usage
        self.use_cache = use_cache
        self.limiter = limiter or RateLimiter()
        self.breaker = breaker or CircuitBreaker()
        self.backoff_s = backoff_s

    @property
    def providers(self) -> list[Provider]:
        return [p for p in (self.primary, self.fallback) if p is not None]

    # bookkeeping ---------------------------------------------------------------------------------
    def _log(self, task, prov_name, model, latency, cin, cout, ok, fb, cached=False, error_code=None, pv=None):
        if not self.log_usage:
            return
        cost = 0.0 if cached else cin / 1e6 * settings.price_in + cout / 1e6 * settings.price_out
        try:
            with session() as db:
                db.add(UsageLog(user_id=current_user.get(), task=task, provider=prov_name, model=model,
                                latency_s=latency, tokens_in=cin, tokens_out=cout, cost_usd=cost, ok=ok,
                                fallback_used=fb, cached=cached, error_code=error_code, prompt_version=pv))
                db.commit()
        except Exception:  # never let usage logging (e.g. a busy SQLite file) break the actual request
            pass

    def _cache_enabled(self) -> bool:
        return settings.cache_enabled if self.use_cache is None else self.use_cache

    def _cache_get(self, key: str, schema: Type[T]) -> Optional[T]:
        if not self._cache_enabled():
            return None
        try:
            with session() as db:
                row = db.get(LLMCacheEntry, key)
                if row is None:
                    return None

                age_h = (utcnow() - row.created_at).total_seconds() / 3600
                if age_h > settings.cache_ttl_hours:
                    db.delete(row)
                    db.commit()
                    return None
                obj = schema.model_validate(row.response)
                row.hits += 1
                db.commit()
                return obj
        except Exception:
            return None

    def _cache_put(self, key: str, task: str, prov: Provider, obj: BaseModel):
        if not self._cache_enabled():
            return
        try:
            with session() as db:
                db.merge(LLMCacheEntry(key=key, task=task, provider=prov.name, model=prov.model,
                                       response=obj.model_dump(mode="json")))
                db.commit()
        except Exception:
            pass

    # one provider ----------------------------------------------------------------------------------
    def _call(self, prov: Provider, task: str, system: str, prompt: str, fb: bool, pv=None):
        """One HTTP call with a single back-off retry for transient failures."""
        for attempt in range(2):
            self.limiter.acquire(prov.name, getattr(prov, "key_count", 1))
            t0 = time.time()
            try:
                c = prov.complete(system, prompt, json_mode=True)
                return c, time.time() - t0
            except ProviderError as e:
                self._log(task, prov.name, prov.model, time.time() - t0, 0, 0, False, fb, error_code=e.code, pv=pv)
                wait = e.retry_after if e.retry_after else self.backoff_s * (attempt + 1)
                if attempt == 0 and e.retryable and wait <= 20:
                    time.sleep(wait)
                    continue
                raise

    def _try(self, prov: Provider, task: str, system: str, prompt: str, schema: Type[T], fb: bool) -> T:
        pv = prompt_version(task, system)
        cur_prompt = prompt
        err = ""
        for attempt in range(2):  # original + one repair attempt with the validation error
            c, latency = self._call(prov, task, system, cur_prompt, fb, pv)
            try:
                obj = schema.model_validate(_extract_json(c.text))
                self._log(task, prov.name, prov.model, latency, c.tokens_in, c.tokens_out, True, fb, pv=pv)
                return obj
            except (json.JSONDecodeError, ValidationError) as e:
                err = str(e)[:600]
                self._log(task, prov.name, prov.model, latency, c.tokens_in, c.tokens_out, False, fb,
                          error_code="provider_bad_output", pv=pv)
                cur_prompt = (f"{prompt}\n\nYour previous answer was invalid: {err}\n"
                              f"Return only valid JSON matching the requested schema.")
        raise ProviderError(f"{prov.name} returned output that does not match the expected format, twice",
                            code="provider_bad_output", source=prov.name,
                            hint="The model is too weak or confused for this task. Try a stronger model.",
                            details={"validation_error": err[:300]})

    # public ------------------------------------------------------------------------------------------
    def complete_json(self, task: str, system: str, prompt: str, schema: Type[T]) -> T:
        if len(prompt) > settings.max_prompt_chars:
            prompt = prompt[:settings.max_prompt_chars] + "\n[input trimmed to fit the model budget]"
        key = cache_key(task, schema, system, prompt)
        hit = self._cache_get(key, schema)
        if hit is not None:
            self._log(task, "cache", "-", 0.0, 0, 0, True, False, cached=True, pv=prompt_version(task, system))
            return hit

        try:
            if self.log_usage:
                check_budget(session, current_user.get())
        except errors.BudgetExceeded as b:
            raise LLMError(b.message, code=b.code, status=429, hint=b.hint, source="api") from b

        attempts: list[dict] = []
        last: Optional[ProviderError] = None
        for i, prov in enumerate(self.providers):
            fb = i > 0
            if not prov.configured:
                e = errors.not_configured(prov.name)
                attempts.append({"provider": prov.name, "code": e.code, "message": e.message, "hint": e.hint})
                last = last or e
                continue
            open_info = self.breaker.is_open(prov.name)
            if open_info:
                attempts.append({"provider": prov.name, "code": open_info.get("code", "circuit_open"),
                                 "message": f"skipped: {open_info.get('message', 'recent failure')} "
                                            f"(retrying in {open_info['retry_after']}s)",
                                 "hint": open_info.get("hint", ""), "retry_after": open_info["retry_after"]})
                continue
            try:
                obj = self._try(prov, task, system, prompt, schema, fb)
                self.breaker.reset(prov.name)
                self._cache_put(key, task, prov, obj)
                return obj
            except ProviderError as e:
                if e.opens_circuit:
                    self.breaker.trip(prov.name, e)
                attempts.append({"provider": prov.name, "model": prov.model, "code": e.code, "message": e.message,
                                 "hint": e.hint, "retry_after": e.retry_after})
                last = e

        raise self._combined(attempts, last)

    @staticmethod
    def _combined(attempts: list[dict], last: Optional[ProviderError]) -> LLMError:
        codes = {a["code"] for a in attempts}
        if codes and codes <= {"provider_rate_limited", "provider_quota_exhausted"}:
            code, status = "llm_rate_limited", 429
        elif codes and codes <= {"provider_not_configured"}:
            code, status = "llm_not_configured", 503
        elif codes and codes <= {"provider_unreachable", "provider_timeout"}:
            code, status = "llm_unreachable", 503
        else:
            code, status = "llm_unavailable", 502
        summary = "; ".join(f"{a['provider']}: {a['message']}" for a in attempts) or "no provider configured"
        hint = next((a["hint"] for a in attempts if a.get("hint") and a["code"] != "provider_not_configured"),
                    attempts[0]["hint"] if attempts else "Set LLM_PRIMARY and an API key in .env.")
        retry = [a["retry_after"] for a in attempts if a.get("retry_after")]
        return LLMError(f"No model provider could answer. {summary}", code=code, status=status, hint=hint,
                        source=last.source if last else "api", retry_after=min(retry) if retry else None,
                        details={"attempts": attempts})

    def status(self) -> dict:
        return {"providers": [{"role": "primary" if i == 0 else "fallback", "provider": p.name, "model": p.model,
                               "configured": p.configured} for i, p in enumerate(self.providers)],
                "circuit_open": self.breaker.snapshot(), "cache_enabled": self._cache_enabled()}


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
