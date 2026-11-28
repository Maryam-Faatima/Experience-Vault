"""One error format for the whole API.

Every failure leaves the backend as:
    {"error": {"code": "...", "message": "...", "hint": "...", "source": "...", "retry_after": 12, "details": {...}}}

`code` is stable and machine readable, `message` says what happened, `hint` says what to do about it,
and `source` says which side failed (api, gemini, groq, ollama, github, database, auth). The React client
uses `code` to decide what to show; it never has to parse free text.
"""
from __future__ import annotations

import logging
from typing import Optional

import httpx

log = logging.getLogger("experience_vault")


class AppError(Exception):
    status = 500
    code = "internal_error"

    def __init__(self, message: str, *, code: Optional[str] = None, status: Optional[int] = None,
                 hint: str = "", source: str = "api", retry_after: Optional[int] = None,
                 details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.status = status or self.status
        self.hint = hint
        self.source = source
        self.retry_after = retry_after
        self.details = details or {}

    def to_dict(self) -> dict:
        d = {"code": self.code, "message": self.message, "hint": self.hint, "source": self.source}
        if self.retry_after is not None:
            d["retry_after"] = self.retry_after
        if self.details:
            d["details"] = self.details
        return {"error": d}


class AuthError(AppError):
    status = 401
    code = "not_authenticated"


class NotFound(AppError):
    status = 404
    code = "not_found"


class BudgetExceeded(AppError):
    status = 429
    code = "daily_budget_exceeded"


class ProviderError(AppError):
    """A model provider failed. Subclass of AppError so it can travel straight to the client."""
    status = 502
    code = "provider_error"

    @property
    def retryable(self) -> bool:
        return self.code in {"provider_rate_limited", "provider_timeout", "provider_unreachable",
                             "provider_server_error", "provider_overloaded"}

    @property
    def opens_circuit(self) -> bool:
        """Failures that will repeat on the next call, so the provider should be skipped for a while."""
        return self.code in {"provider_rate_limited", "provider_quota_exhausted", "provider_auth_failed",
                             "provider_model_not_found", "provider_not_configured"}


_STATUS_MAP = {
    400: ("provider_bad_request", 502, "The provider rejected the request format. Check the model name and settings."),
    401: ("provider_auth_failed", 502, "The API key was rejected. Check {key} in .env: no quotes, no spaces, a key "
                                       "from the provider's own console, then restart the API server."),
    403: ("provider_auth_failed", 502, "The key is valid but not allowed to use this model or API. Check the key's "
                                       "permissions and that the API is enabled for the project."),
    404: ("provider_model_not_found", 502, "The model '{model}' does not exist or your account cannot use it. "
                                           "Set {model_var} in .env to a model listed in the provider console."),
    408: ("provider_timeout", 504, "The provider took too long. Try again; long CVs take longer."),
    413: ("provider_bad_request", 502, "The input is too large for this model. Upload a shorter document."),
    429: ("provider_rate_limited", 429, "Too many requests for this key. The app waits and retries automatically; "
                                        "if it keeps happening, lower RPM_{prov} in .env or wait for the quota to reset."),
    500: ("provider_server_error", 502, "The provider had an internal error. Try again in a minute."),
    502: ("provider_server_error", 502, "The provider's gateway failed. Try again in a minute."),
    503: ("provider_overloaded", 503, "The provider is overloaded. The app will try the fallback provider."),
    504: ("provider_timeout", 504, "The provider timed out. Try again."),
}

_KEY_VARS = {"gemini": ("GEMINI_API_KEY", "GEMINI_MODEL"), "groq": ("GROQ_API_KEY", "GROQ_MODEL"),
             "ollama": ("(none needed)", "OLLAMA_MODEL")}


def _quota_exhausted(body: str) -> bool:
    b = body.lower()
    return any(s in b for s in ("quota", "resource_exhausted", "exceeded your current", "billing",
                                "tokens per day", "requests per day"))


def from_http(provider: str, model: str, status: int, body: str, retry_after_header: Optional[str] = None) -> ProviderError:
    """Turn a provider HTTP response into a precise ProviderError."""
    key_var, model_var = _KEY_VARS.get(provider, ("API key", "model"))
    code, http_status, hint = _STATUS_MAP.get(status, ("provider_error", 502, "Unexpected response from the provider."))
    if status == 429 and _quota_exhausted(body):
        code, hint = "provider_quota_exhausted", ("The daily or monthly quota for this key is used up. It resets on "
                                                  "the provider's schedule; until then the app uses the fallback provider.")
    if status == 400 and ("api key" in body.lower() or "api_key_invalid" in body.lower()):
        code, http_status = "provider_auth_failed", 502
        hint = _STATUS_MAP[401][2]
    retry_after = None
    if retry_after_header:
        try:
            retry_after = max(1, int(float(retry_after_header)))
        except ValueError:
            retry_after = None
    labels = {"provider_auth_failed": "rejected the API key", "provider_model_not_found": f"does not offer model '{model}'",
              "provider_rate_limited": "is rate limiting this key", "provider_quota_exhausted": "quota is exhausted",
              "provider_server_error": "returned a server error", "provider_overloaded": "is overloaded",
              "provider_timeout": "timed out", "provider_bad_request": "rejected the request"}
    msg = f"{provider} {labels.get(code, 'failed')} (HTTP {status})"
    return ProviderError(msg, code=code, status=http_status, source=provider, retry_after=retry_after,
                         hint=hint.format(key=key_var, model=model, model_var=model_var, prov=provider.upper()),
                         details={"http_status": status, "provider_message": _short(body)})


def from_network(provider: str, url: str, exc: Exception) -> ProviderError:
    """Explain WHY a provider could not be reached, not just that it failed."""
    text = str(exc).lower()
    host = httpx.URL(url).host if url else provider
    if isinstance(exc, (httpx.ConnectTimeout, httpx.PoolTimeout)):
        code, why, hint = "provider_unreachable", f"connection to {host} timed out", \
            "Your network may be blocking the host, or a VPN/firewall/proxy is slow. Check your internet connection."
    elif isinstance(exc, (httpx.ReadTimeout, httpx.WriteTimeout)):
        code, why, hint = "provider_timeout", f"{host} accepted the connection but did not answer in time", \
            "The model is slow or overloaded. Try again, or raise PROVIDER_TIMEOUT_S."
    elif isinstance(exc, httpx.ProxyError):
        code, why, hint = "provider_unreachable", "the HTTP proxy refused the connection", \
            "Check HTTP_PROXY / HTTPS_PROXY in your environment."
    elif "getaddrinfo" in text or "name or service not known" in text or "nodename nor servname" in text \
            or "temporary failure in name resolution" in text or "no address associated" in text:
        code, why, hint = "provider_unreachable", f"DNS lookup for {host} failed", \
            "You appear to be offline or your DNS cannot resolve the host. Check your internet connection."
    elif "refused" in text or "10061" in text:
        code, why = "provider_unreachable", f"{host} refused the connection"
        hint = ("Nothing is listening at that address. Start Ollama with 'ollama serve' and check OLLAMA_URL."
                if provider == "ollama" else "The service is down or a firewall is blocking the port.")
    elif "certificate" in text or "ssl" in text:
        code, why, hint = "provider_unreachable", f"TLS/SSL handshake with {host} failed", \
            "A proxy or antivirus may be intercepting HTTPS, or the system clock is wrong."
    else:
        code, why, hint = "provider_unreachable", f"could not connect to {host}", \
            "Check your internet connection and any firewall or VPN."
    return ProviderError(f"{provider} is unreachable: {why}", code=code,
                         status=504 if code == "provider_timeout" else 503,
                         source=provider, hint=hint, details={"exception": type(exc).__name__, "url_host": host})


def not_configured(provider: str) -> ProviderError:
    key_var, _ = _KEY_VARS.get(provider, ("API key", ""))
    return ProviderError(f"{provider} is not configured: {key_var} is empty", code="provider_not_configured",
                         status=503, source=provider,
                         hint=f"Add {key_var} to .env and restart the API server.")


def _short(body: str, n: int = 300) -> str:
    """Pull the human part out of a provider error body without dumping JSON at the user."""
    import json
    try:
        j = json.loads(body)
        e = j.get("error", j)
        if isinstance(e, dict):
            return str(e.get("message") or e)[:n]
        return str(e)[:n]
    except Exception:
        return body.strip()[:n]


def install_handlers(app):
    """Register JSON error handlers on the FastAPI app."""
    from fastapi import Request
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse
    from sqlalchemy.exc import OperationalError, SQLAlchemyError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    def _resp(err: AppError) -> JSONResponse:
        headers = {"Retry-After": str(err.retry_after)} if err.retry_after else None
        return JSONResponse(err.to_dict(), status_code=err.status, headers=headers)

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        log.warning("%s: %s", exc.code, exc.message)
        return _resp(exc)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        codes = {400: "bad_request", 401: "not_authenticated", 403: "forbidden", 404: "not_found",
                 405: "method_not_allowed", 409: "conflict"}
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return _resp(AppError(detail or "request failed", code=codes.get(exc.status_code, "http_error"),
                              status=exc.status_code))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        fields = [".".join(str(p) for p in e.get("loc", [])[1:]) + ": " + e.get("msg", "") for e in exc.errors()]
        return _resp(AppError("Some fields are missing or invalid", code="invalid_input", status=422,
                              hint="; ".join(fields)[:400], details={"fields": fields}))

    @app.exception_handler(OperationalError)
    async def _db_error(_: Request, exc: OperationalError):
        locked = "locked" in str(exc).lower()
        return _resp(AppError("The database is busy" if locked else "The database could not be opened",
                              code="database_busy" if locked else "database_unavailable", status=503,
                              source="database",
                              hint="Another request is writing. Try again." if locked
                              else "Check DATABASE_URL and that the folder is writable."))

    @app.exception_handler(SQLAlchemyError)
    async def _db_generic(_: Request, exc: SQLAlchemyError):
        log.exception("database error")
        return _resp(AppError("A database error occurred", code="database_error", source="database",
                              hint="See the API server log for details."))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        # This handler runs OUTSIDE the CORS middleware, so without the header below the browser would hide
        # this reply and the page would wrongly report a CORS problem instead of the real error.
        log.exception("unhandled error")
        resp = _resp(AppError(f"Unexpected server error: {type(exc).__name__}: {str(exc)[:200]}",
                              code="internal_error",
                              hint="This is a bug in the API. The terminal running the API has the full traceback."))
        from .config import settings
        origin = request.headers.get("origin")
        if origin and (origin in settings.cors_origins or "*" in settings.cors_origins):
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Credentials"] = "true"
            resp.headers["Vary"] = "Origin"
        return resp
