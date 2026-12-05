"""FastAPI backend. Users log in with email and password (app/auth.py); every route below needs a token.

Errors always come back as {"error": {code, message, hint, source, ...}} (see app/errors.py).
"""
from __future__ import annotations

import datetime as dt
import logging
import time
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy import case, func, select, text

from . import embeddings, errors
from .agent.assistant import Assistant
from .auth import current_user_id as uid
from .auth import get_db, router as auth_router
from .config import settings
from .db import (ApprovalRequest, ArtefactVersion, AuditEvent, Conflict, LLMCacheEntry, UsageLog, User, session,
                 utcnow)
from .ingest import pipeline
from .llm import get_router
from .security import delete_tokens, store_token
from .sync import devto, platforms, readme, tools
from .tailor import export
from .tailor.writer import generate_cv
from .vault import drift as drift_mod, service, skill_proof, stale

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs the full request URL at INFO, which includes the provider API key in a query string: keep it out of the logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

app = FastAPI(title="Experience Vault", version="0.2")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["Retry-After"])
errors.install_handlers(app)
app.include_router(auth_router)


@app.exception_handler(httpx.HTTPError)
async def _outbound_network(_: Request, exc: httpx.HTTPError):
    url = str(exc.request.url) if getattr(exc, "_request", None) is not None else ""
    host = httpx.URL(url).host if url else "external service"
    src = "github" if "github" in host else host
    err = errors.from_network(src, url, exc) if isinstance(exc, httpx.RequestError) else \
        errors.AppError(f"{host} returned an error", code="external_error", status=502, source=src)
    return JSONResponse(err.to_dict(), status_code=err.status)


def entry_dict(e) -> dict:
    return {"id": e.id, "kind": e.kind, "section": e.section, "title": e.title, "role": e.role, "organisation": e.organisation,
            "start": e.start, "end": e.end, "url": e.url, "description": e.description, "tech_stack": e.tech_stack,
            "impact": e.impact, "missing": e.missing, "status": e.status,
            "sources": [{"source_id": v.source_id, "field": v.field, "method": v.method, "span": v.span} for v in e.evidence]}


def _not_found(what: str) -> errors.NotFound:
    return errors.NotFound(f"{what} not found", hint="It may have been deleted, or it belongs to another account.")


# --- health ------------------------------------------------------------------------------------------
@app.get("/health")
def health():
    """Liveness plus configuration. Makes no calls to model providers."""
    db_ok, db_msg = True, "ok"
    try:
        with session() as db:
            db.execute(text("SELECT 1"))
    except Exception as e:
        db_ok, db_msg = False, f"{type(e).__name__}: {str(e)[:120]}"
    r = get_router()
    return {"ok": db_ok, "database": db_msg, "embedder": embeddings.mode(),
            "llm_primary": settings.llm_primary, "llm_fallback": settings.llm_fallback, **r.status(),
            "time": utcnow().isoformat() + "Z"}


_provider_cache: dict = {"at": 0.0, "data": None}


@app.get("/health/providers")
def health_providers(refresh: bool = False):
    """Checks each provider's key and model WITHOUT generating text (no quota used). Cached for 60 s."""
    if not refresh and _provider_cache["data"] and time.time() - _provider_cache["at"] < 60:
        return _provider_cache["data"]
    r = get_router()
    checks = []
    for i, p in enumerate(r.providers):
        c = p.check()
        c["role"] = "primary" if i == 0 else "fallback"
        open_info = r.breaker.is_open(p.name)
        if open_info:
            c["circuit_open"] = open_info
        checks.append(c)
    data = {"providers": checks, "any_ok": any(c["ok"] for c in checks), "checked_at": utcnow().isoformat() + "Z"}
    _provider_cache.update(at=time.time(), data=data)
    return data


# --- import ------------------------------------------------------------------------------------------
class TextImport(BaseModel):
    name: str = "pasted text"
    text: str
    kind: str = "text"
    force: bool = False


@app.post("/import/file")
async def import_file(kind: str = Form("cv"), force: bool = Form(False), file: UploadFile = File(...),
                      db=Depends(get_db), user: str = Depends(uid)):
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise errors.AppError("The file is larger than 10 MB", code="file_too_large", status=413,
                              hint="Upload a smaller file, or paste the text instead.")
    return pipeline.import_file(db, user, file.filename or "upload", data, kind, force=force)


@app.post("/import/text")
def import_text(body: TextImport, db=Depends(get_db), user: str = Depends(uid)):
    if len(body.text.strip()) < 20:
        raise errors.AppError("The text is too short to extract anything", code="text_too_short", status=422,
                              hint="Paste at least a full sentence about a project, job or course.")
    return pipeline.import_text(db, user, body.name, body.text, body.kind, force=body.force)


class GHImport(BaseModel):
    username: str
    limit: int = 12


@app.post("/import/github")
def import_github(body: GHImport, db=Depends(get_db), user: str = Depends(uid)):
    return pipeline.import_github(db, user, body.username.strip(), max(1, min(body.limit, 30)))


# --- vault -------------------------------------------------------------------------------------------
@app.get("/entries")
def entries(status: Optional[str] = None, db=Depends(get_db), user: str = Depends(uid)):
    return [entry_dict(e) for e in service.list_entries(db, user, status)]


@app.patch("/entries/{entry_id}")
def patch_entry(entry_id: int, fields: dict, db=Depends(get_db), user: str = Depends(uid)):
    try:
        return entry_dict(service.update_entry(db, user, entry_id, fields))
    except KeyError:
        raise _not_found("Entry")


@app.delete("/entries/{entry_id}")
def remove_entry(entry_id: int, db=Depends(get_db), user: str = Depends(uid)):
    try:
        service.delete_entry(db, user, entry_id)
    except KeyError:
        raise _not_found("Entry")
    return {"deleted": True}


@app.post("/entries/{entry_id}/confirm")
def confirm(entry_id: int, db=Depends(get_db), user: str = Depends(uid)):
    try:
        return entry_dict(service.confirm_entry(db, user, entry_id))
    except KeyError:
        raise _not_found("Entry")


class MergeBody(BaseModel):
    keep_id: int
    incoming_id: int
    resolutions: dict[str, str] = {}


@app.post("/entries/merge")
def merge(body: MergeBody, db=Depends(get_db), user: str = Depends(uid)):
    try:
        return entry_dict(service.merge(db, user, body.keep_id, body.incoming_id, body.resolutions))
    except KeyError:
        raise _not_found("Entry")


@app.get("/conflicts")
def conflicts(db=Depends(get_db), user: str = Depends(uid)):
    rows = db.scalars(select(Conflict).where(Conflict.user_id == user, Conflict.resolution.is_(None)))
    return [{"id": c.id, "entry_id": c.entry_id, "incoming_id": c.other_entry_id, "field": c.field,
             "existing": c.value_a, "incoming": c.value_b} for c in rows]


# --- CV ----------------------------------------------------------------------------------------------
class CVRequest(BaseModel):
    job_description: str
    mode: str = "full"
    name: str = "Your Name"


@app.post("/cv/generate")
def cv_generate(body: CVRequest, db=Depends(get_db), user: str = Depends(uid)):
    if len(body.job_description.strip()) < 10:
        raise errors.AppError("The job description is too short", code="jd_too_short", status=422,
                              hint="Paste the full job advert, including the requirements section.")
    ents = service.list_entries(db, user, "confirmed")
    if not ents:
        raise errors.AppError("Your vault has no confirmed entries yet", code="vault_empty", status=400,
                              hint="Import a CV or repositories, then confirm entries on the Vault page.")
    res = generate_cv(db, user, body.job_description, ents, mode=body.mode)  # LLMError -> JSON via handler
    d = res.as_dict()
    d["version_id"] = res.version_id  # type: ignore[attr-defined]
    return d


@app.get("/cv/versions")
def cv_versions(db=Depends(get_db), user: str = Depends(uid)):
    rows = db.scalars(select(ArtefactVersion).where(ArtefactVersion.user_id == user, ArtefactVersion.kind == "cv")
                      .order_by(ArtefactVersion.id.desc()).limit(30))
    return [{"id": v.id, "state": v.state, "created_at": v.created_at.isoformat(),
             "target": (v.target or "")[:120]} for v in rows]


@app.get("/cv/{version_id}")
def cv_get(version_id: int, db=Depends(get_db), user: str = Depends(uid)):
    v = db.get(ArtefactVersion, version_id)
    if not v or v.user_id != user:
        raise _not_found("CV version")
    return {"id": v.id, "state": v.state, "content": v.content, "target": v.target}


@app.get("/cv/{version_id}/export")
def cv_export(version_id: int, fmt: str = "pdf", name: str = "", db=Depends(get_db), user: str = Depends(uid)):
    v = db.get(ArtefactVersion, version_id)
    if not v or v.user_id != user:
        raise _not_found("CV version")
    u = db.get(User, user)
    profile = (u.profile if u else None) or {}
    # Name on the CV: what was typed, else the Profile page, else the account name.
    typed = name.strip()
    who = typed if typed and typed != "Your Name" else (profile.get("full_name") or (u.name if u else "") or "Your Name")
    if fmt == "docx":
        return Response(export.to_docx(who, v.content, profile),
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return Response(export.to_pdf(who, v.content, profile), media_type="application/pdf")


# --- profile (contact details printed on the CV) -----------------------------------------------------
PROFILE_FIELDS = ("full_name", "email", "phone", "city", "linkedin", "github", "website")


class ProfileBody(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    linkedin: str = ""
    github: str = ""
    website: str = ""


def _profile_dict(u: Optional[User]) -> dict:
    p = (u.profile if u else None) or {}
    out = {k: p.get(k, "") for k in PROFILE_FIELDS}
    if not out["full_name"] and u:
        out["full_name"] = u.name or ""
    if not out["email"] and u:
        out["email"] = u.email or ""
    return out


@app.get("/profile")
def get_profile(db=Depends(get_db), user: str = Depends(uid)):
    return _profile_dict(db.get(User, user))


@app.put("/profile")
def put_profile(body: ProfileBody, db=Depends(get_db), user: str = Depends(uid)):
    u = db.get(User, user)
    if not u:
        raise _not_found("Account")
    clean = {k: (getattr(body, k) or "").strip()[:200] for k in PROFILE_FIELDS}
    if clean["email"] and ("@" not in clean["email"] or " " in clean["email"]):
        raise errors.AppError("That email address is not valid", code="invalid_email", status=422,
                              hint="Use the format name@example.com.")
    u.profile = clean
    db.commit()
    return _profile_dict(u)


# --- assistant (RAG + tool calling) ------------------------------------------------------------------
class ChatTurn(BaseModel):
    role: str
    content: str


class ChatBody(BaseModel):
    message: str
    history: list[ChatTurn] = []


@app.post("/assistant/chat")
def assistant_chat(body: ChatBody, db=Depends(get_db), user: str = Depends(uid)):
    if not body.message.strip():
        raise errors.AppError("Type a question first", code="empty_message", status=422)
    return Assistant(db, user).run(body.message.strip()[:2000], [t.model_dump() for t in body.history])


# --- GitHub sync -------------------------------------------------------------------------------------
class TokenBody(BaseModel):
    token: str
    note: str = ""


@app.post("/github/token")
def github_token(body: TokenBody, db=Depends(get_db), user: str = Depends(uid)):
    store_token(db, user, "github", body.token, body.note)
    return {"stored": True}


class ProposeBody(BaseModel):
    owner: str
    repo: Optional[str] = None  # empty = the profile repository owner/owner


@app.post("/sync/readme/propose")
def propose(body: ProposeBody, db=Depends(get_db), user: str = Depends(uid)):
    ents = service.list_entries(db, user, "confirmed")
    req = readme.propose_readme_diff(db, user, body.owner.strip(), ents, repo=(body.repo or "").strip() or None)
    return {"id": req.id, "diff": req.diff, "status": req.status}


@app.get("/approvals")
def approvals(db=Depends(get_db), user: str = Depends(uid)):
    rows = db.scalars(select(ApprovalRequest).where(ApprovalRequest.user_id == user).order_by(ApprovalRequest.id.desc()))
    return [{"id": r.id, "action": r.action, "target": r.target, "status": r.status, "diff": r.diff} for r in rows]


class Decision(BaseModel):
    approve: bool


@app.post("/approvals/{rid}/decide")
def decide(rid: int, body: Decision, db=Depends(get_db), user: str = Depends(uid)):
    try:
        r = readme.decide(db, user, rid, body.approve)
    except KeyError:
        raise _not_found("Approval request")
    except PermissionError as e:
        raise errors.AppError(str(e), code="approval_conflict", status=409)
    return {"id": r.id, "status": r.status}


@app.post("/approvals/{rid}/push")
def push(rid: int, db=Depends(get_db), user: str = Depends(uid)):
    req = db.get(ApprovalRequest, rid)
    try:
        if req and req.user_id == user and req.action == devto.ACTION:
            out = devto.publish_draft(db, user, rid)
            return {"pushed": True, "draft": out}
        out = readme.push_readme(db, user, rid)
    except KeyError:
        raise _not_found("Approval request")
    except readme.ApprovalRequired as e:
        raise errors.AppError(str(e), code="approval_required", status=403,
                              hint="Approve the change first. Nothing is sent anywhere without your approval.")
    return {"pushed": True, "commit": out.get("commit", {}).get("sha")}


# --- other platforms: LinkedIn / Rozee.pk text (suggest only), dev.to drafts (approval gate), stale CVs ----
class PlatformBody(BaseModel):
    current_text: str = ""


@app.post("/platforms/{platform}/suggest")
def platform_suggest(platform: str, body: PlatformBody, db=Depends(get_db), user: str = Depends(uid)):
    ents = service.list_entries(db, user, "confirmed")
    if not ents:
        raise errors.AppError("Your vault has no confirmed entries yet", code="vault_empty", status=400,
                              hint="Import a CV or repositories, then confirm entries on the Vault page.")
    try:
        return platforms.suggest(db, user, platform, ents, body.current_text[:6000])
    except platforms.PlatformError as e:
        raise errors.AppError(str(e), code="unknown_platform", status=404, hint="Use linkedin or rozee.")


class DevtoPropose(BaseModel):
    entry_id: int


@app.post("/devto/token")
def devto_token(body: TokenBody, db=Depends(get_db), user: str = Depends(uid)):
    store_token(db, user, "devto", body.token, body.note)
    return {"stored": True}


@app.post("/devto/propose")
def devto_propose(body: DevtoPropose, db=Depends(get_db), user: str = Depends(uid)):
    from .db import Entry
    e = db.get(Entry, body.entry_id)
    if not e or e.user_id != user:
        raise _not_found("Entry")
    try:
        req = devto.propose_draft(db, user, e)
    except KeyError:
        raise errors.AppError("Only confirmed entries can be turned into an article", code="entry_not_confirmed",
                              status=409, hint="Confirm the entry on the Vault page first.")
    return {"id": req.id, "diff": req.diff, "status": req.status, "dropped": getattr(req, "dropped", [])}


@app.get("/stale")
def stale_cvs(db=Depends(get_db), user: str = Depends(uid)):
    return stale.stale_report(db, user)


@app.get("/drift")
def drift(db=Depends(get_db), user: str = Depends(uid)):
    return drift_mod.drift_report(db, user)


@app.get("/skills/verified")
def skills_verified(db=Depends(get_db), user: str = Depends(uid)):
    return skill_proof.skill_proof(db, user)


class AgentBody(BaseModel):
    request: str


@app.post("/agent")
def agent(body: AgentBody, db=Depends(get_db), user: str = Depends(uid)):
    return tools.plan_and_run({"db": db, "user_id": user}, body.request)


# --- usage, audit, account ---------------------------------------------------------------------------
@app.get("/usage")
def usage(db=Depends(get_db), user: str = Depends(uid)):
    rows = db.execute(select(UsageLog.task, func.count(), func.avg(UsageLog.latency_s), func.sum(UsageLog.cost_usd),
                             func.sum(case((UsageLog.ok.is_(False), 1), else_=0)), func.sum(case((UsageLog.cached.is_(True), 1), else_=0)))
                      .where(UsageLog.user_id == user).group_by(UsageLog.task)).all()
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    live_today = db.scalar(select(func.count()).select_from(UsageLog).where(
        UsageLog.user_id == user, UsageLog.cached.is_(False), UsageLog.created_at >= start)) or 0
    week = db.execute(select(func.date(UsageLog.created_at), func.count(), func.sum(case((UsageLog.cached.is_(True), 1), else_=0)))
                      .where(UsageLog.user_id == user,
                             UsageLog.created_at >= utcnow() - dt.timedelta(days=7))
                      .group_by(func.date(UsageLog.created_at)).order_by(func.date(UsageLog.created_at))).all()
    return {
        "by_task": [{"task": t, "calls": n, "avg_latency_s": round(a or 0, 3), "cost_usd": round(c or 0, 5),
                     "failures": int(f or 0), "cache_hits": int(h or 0)} for t, n, a, c, f, h in rows],
        "today": {"live_calls": live_today, "limit": settings.daily_llm_calls_per_user},
        "daily": [{"date": str(d), "calls": int(n), "cache_hits": int(h or 0)} for d, n, h in week],
        "cache_entries": db.scalar(select(func.count()).select_from(LLMCacheEntry)) or 0,
    }


def _pct(vals: list, q: float):
    if not vals:
        return None
    v = sorted(vals)
    return round(v[min(len(v) - 1, int(round(q * (len(v) - 1))))], 3)


@app.get("/observability")
def observability(limit: int = 1000, db=Depends(get_db), user: str = Depends(uid)):
    """AI observability for the signed-in user: per prompt version latency (p50/p95), failure rate, fallback rate, cost."""
    rows = db.scalars(select(UsageLog).where(UsageLog.user_id == user, UsageLog.cached.is_(False))
                      .order_by(UsageLog.id.desc()).limit(min(limit, 5000))).all()
    groups: dict = {}
    for r in rows:
        groups.setdefault(r.prompt_version or f"{r.task}@unversioned", []).append(r)

    def summarise(rs):
        lat = [r.latency_s for r in rs if r.ok]
        return {"calls": len(rs), "failure_rate": round(sum(not r.ok for r in rs) / len(rs), 4),
                "fallback_rate": round(sum(bool(r.fallback_used) for r in rs) / len(rs), 4),
                "p50_latency_s": _pct(lat, 0.5), "p95_latency_s": _pct(lat, 0.95),
                "cost_usd": round(sum(r.cost_usd or 0 for r in rs), 5),
                "tokens_in": sum(r.tokens_in or 0 for r in rs), "tokens_out": sum(r.tokens_out or 0 for r in rs),
                "errors": sorted({r.error_code for r in rs if r.error_code})}
    return {"overall": summarise(rows) if rows else None,
            "by_prompt_version": {k: summarise(v) for k, v in sorted(groups.items())}}


@app.get("/audit")
def audit_log(limit: int = 100, db=Depends(get_db), user: str = Depends(uid)):
    rows = db.scalars(select(AuditEvent).where(AuditEvent.user_id == user).order_by(AuditEvent.id.desc()).limit(limit))
    return [{"id": a.id, "actor": a.actor, "action": a.action, "detail": a.detail, "at": a.created_at.isoformat()} for a in rows]


@app.delete("/me")
def delete_me(db=Depends(get_db), user: str = Depends(uid)):
    service.delete_all_data(db, user)
    delete_tokens(db, user)
    return {"deleted": True}
