"""Quota protection that sits in front of every provider call.

RateLimiter   keeps our own request rate under the provider's free-tier limit, so we wait a few
              seconds locally instead of getting a 429 and burning a retry.
CircuitBreaker remembers that a provider just failed in a way that will repeat (bad key, missing
              model, quota exhausted, rate limited) and skips it for a cooldown period, so every
              request in that window goes straight to the fallback instead of failing twice.
current_user  a context variable the API sets per request, so usage and budgets are per user.
"""
from __future__ import annotations

import contextvars
import threading
import time
from collections import deque
from typing import Optional

from .. import errors
from ..config import settings

current_user: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("current_user", default=None)


class RateLimiter:
    def __init__(self, rpm: dict[str, int] | None = None, max_wait_s: float = 20.0):
        self.rpm = rpm if rpm is not None else {"gemini": settings.rpm_gemini, "groq": settings.rpm_groq,
                                                "ollama": settings.rpm_ollama}
        self.max_wait_s = max_wait_s
        self._calls: dict[str, deque] = {}
        self._lock = threading.Lock()

    def acquire(self, provider: str, keys: int = 1) -> float:
        """Blocks until a call is allowed. Returns seconds waited. Raises if the wait would be too long.
        With several keys the provider's per-minute allowance grows with the number of keys."""
        limit = self.rpm.get(provider, 0) * max(1, keys)
        if limit <= 0:
            return 0.0
        waited = 0.0
        while True:
            with self._lock:
                q = self._calls.setdefault(provider, deque())
                now = time.monotonic()
                while q and now - q[0] >= 60:
                    q.popleft()
                if len(q) < limit:
                    q.append(now)
                    return waited
                wait = 60 - (now - q[0]) + 0.05
            if waited + wait > self.max_wait_s:
                raise errors.ProviderError(
                    f"{provider} paused locally: {limit} requests per minute already used",
                    code="provider_rate_limited", status=429, source=provider, retry_after=int(wait) + 1,
                    hint=f"This limit protects your free-tier quota. Wait {int(wait) + 1}s or raise RPM_{provider.upper()} in .env.")
            time.sleep(wait)
            waited += wait


class CircuitBreaker:
    def __init__(self):
        self._open_until: dict[str, float] = {}
        self._last: dict[str, dict] = {}
        self._lock = threading.Lock()

    def is_open(self, provider: str) -> Optional[dict]:
        with self._lock:
            until = self._open_until.get(provider, 0)
            if until > time.monotonic():
                info = dict(self._last.get(provider, {}))
                info["retry_after"] = int(until - time.monotonic()) + 1
                return info
            return None

    def trip(self, provider: str, err: errors.ProviderError):
        if err.code in ("provider_rate_limited",):
            cool = err.retry_after or settings.cooldown_rate_limit_s
        elif err.code == "provider_quota_exhausted":
            cool = max(settings.cooldown_auth_s, err.retry_after or 0)
        else:
            cool = settings.cooldown_auth_s
        with self._lock:
            self._open_until[provider] = time.monotonic() + cool
            self._last[provider] = {"code": err.code, "message": err.message, "hint": err.hint}

    def reset(self, provider: str | None = None):
        with self._lock:
            if provider:
                self._open_until.pop(provider, None)
            else:
                self._open_until.clear()

    def snapshot(self) -> dict:
        out = {}
        for p in list(self._open_until):
            info = self.is_open(p)
            if info:
                out[p] = info
        return out


def check_budget(db_session_factory, user_id: Optional[str]):
    """Raise BudgetExceeded when this user has used up today's live model calls."""
    limit = settings.daily_llm_calls_per_user
    if not user_id or limit <= 0:
        return
    import datetime as dt
    from sqlalchemy import func, select
    from ..db import UsageLog
    start = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
    with db_session_factory() as db:
        used = db.scalar(select(func.count()).select_from(UsageLog).where(
            UsageLog.user_id == user_id, UsageLog.cached.is_(False), UsageLog.created_at >= start)) or 0
    if used >= limit:
        raise errors.BudgetExceeded(
            f"Daily limit reached: {used} of {limit} model calls used today", source="api", retry_after=None,
            hint="Cached results still work. The limit resets at 00:00 UTC; an admin can raise "
                 "DAILY_LLM_CALLS_PER_USER in .env.")
