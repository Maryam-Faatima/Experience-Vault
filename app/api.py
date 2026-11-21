"""FastAPI backend. User identity comes from the X-User-Id header in this stage
(Supabase JWT authentication is the Assignment 4 hardening step)."""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select

from . import embeddings
from .config import settings
from .db import ApprovalRequest, ArtefactVersion, AuditEvent, Conflict, UsageLog, session
from .ingest import pipeline
from .llm.router import LLMError
from .security import delete_tokens, store_token
from .sync import readme, tools
from .tailor import export
from .tailor.writer import generate_cv
from .vault import service

app = FastAPI(title="Experience Vault", version="0.1")


def get_db():
    db = session()
    try:
        yield db
    finally:
        db.close()


def uid(x_user_id: str = Header(default="demo")) -> str:
    return x_user_id


def entry_dict(e) -> dict:
    return {"id": e.id, "kind": e.kind, "title": e.title, "role": e.role, "organisation": e.organisation,
            "start": e.start, "end": e.end, "url": e.url, "description": e.description, "tech_stack": e.tech_stack,
            "impact": e.impact, "missing": e.missing, "status": e.status,
            "sources": [{"source_id": v.source_id, "field": v.field, "method": v.method, "span": v.span} for v in e.evidence]}


@app.get("/health")
def health():
    return {"ok": True, "embedder": embeddings.mode(), "llm_primary": settings.llm_primary, "llm_fallback": settings.llm_fallback}


class TextImport(BaseModel):
    name: str = "pasted text"
    text: str
    kind: str = "text"


@app.post("/import/file")
async def import_file(kind: str = Form("cv"), file: UploadFile = File(...), db=Depends(get_db), user: str = Depends(uid)):
    data = await file.read()
    return pipeline.import_file(db, user, file.filename or "upload", data, kind)


@app.post("/import/text")
def import_text(body: TextImport, db=Depends(get_db), user: str = Depends(uid)):
    return pipeline.import_text(db, user, body.name, body.text, body.kind)


class GHImport(BaseModel):
    username: str
    limit: int = 12


@app.post("/import/github")
def import_github(body: GHImport, db=Depends(get_db), user: str = Depends(uid)):
    return pipeline.import_github(db, user, body.username, body.limit)


@app.get("/entries")
def entries(status: Optional[str] = None, db=Depends(get_db), user: str = Depends(uid)):
    return [entry_dict(e) for e in service.list_entries(db, user, status)]


@app.patch("/entries/{entry_id}")
def patch_entry(entry_id: int, fields: dict, db=Depends(get_db), user: str = Depends(uid)):
    try:
        return entry_dict(service.update_entry(db, user, entry_id, fields))
    except KeyError:
        raise HTTPException(404)


@app.post("/entries/{entry_id}/confirm")
def confirm(entry_id: int, db=Depends(get_db), user: str = Depends(uid)):
    try:
        return entry_dict(service.confirm_entry(db, user, entry_id))
    except KeyError:
        raise HTTPException(404)


class MergeBody(BaseModel):
    keep_id: int
    incoming_id: int
    resolutions: dict[str, str] = {}


@app.post("/entries/merge")
def merge(body: MergeBody, db=Depends(get_db), user: str = Depends(uid)):
    try:
        return entry_dict(service.merge(db, user, body.keep_id, body.incoming_id, body.resolutions))
    except KeyError:
        raise HTTPException(404)


@app.get("/conflicts")
def conflicts(db=Depends(get_db), user: str = Depends(uid)):
    rows = db.scalars(select(Conflict).where(Conflict.user_id == user, Conflict.resolution.is_(None)))
    return [{"id": c.id, "entry_id": c.entry_id, "incoming_id": c.other_entry_id, "field": c.field,
             "existing": c.value_a, "incoming": c.value_b} for c in rows]


class CVRequest(BaseModel):
    job_description: str
    mode: str = "full"
    name: str = "Your Name"


@app.post("/cv/generate")
def cv_generate(body: CVRequest, db=Depends(get_db), user: str = Depends(uid)):
    ents = service.list_entries(db, user, "confirmed")
    if not ents:
        raise HTTPException(400, "the vault has no confirmed entries yet")
    try:
        res = generate_cv(db, user, body.job_description, ents, mode=body.mode)
    except LLMError as e:
        raise HTTPException(502, f"model unavailable: {e}")
    d = res.as_dict()
    d["version_id"] = res.version_id  # type: ignore[attr-defined]
    return d


@app.get("/cv/{version_id}/export")
def cv_export(version_id: int, fmt: str = "pdf", name: str = "Your Name", db=Depends(get_db), user: str = Depends(uid)):
    v = db.get(ArtefactVersion, version_id)
    if not v or v.user_id != user:
        raise HTTPException(404)
    if fmt == "docx":
        return Response(export.to_docx(name, v.content), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return Response(export.to_pdf(name, v.content), media_type="application/pdf")


class TokenBody(BaseModel):
    token: str
    note: str = ""


@app.post("/github/token")
def github_token(body: TokenBody, db=Depends(get_db), user: str = Depends(uid)):
    store_token(db, user, "github", body.token, body.note)
    return {"stored": True}


class ProposeBody(BaseModel):
    owner: str


@app.post("/sync/readme/propose")
def propose(body: ProposeBody, db=Depends(get_db), user: str = Depends(uid)):
    ents = service.list_entries(db, user, "confirmed")
    req = readme.propose_readme_diff(db, user, body.owner, ents)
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
        raise HTTPException(404)
    except PermissionError as e:
        raise HTTPException(409, str(e))
    return {"id": r.id, "status": r.status}


@app.post("/approvals/{rid}/push")
def push(rid: int, db=Depends(get_db), user: str = Depends(uid)):
    try:
        out = readme.push_readme(db, user, rid)
    except KeyError:
        raise HTTPException(404)
    except readme.ApprovalRequired as e:
        raise HTTPException(403, str(e))
    return {"pushed": True, "commit": out.get("commit", {}).get("sha")}


class AgentBody(BaseModel):
    request: str


@app.post("/agent")
def agent(body: AgentBody, db=Depends(get_db), user: str = Depends(uid)):
    try:
        return tools.plan_and_run({"db": db, "user_id": user}, body.request)
    except LLMError as e:
        raise HTTPException(502, str(e))


@app.get("/usage")
def usage(db=Depends(get_db)):
    rows = db.execute(select(UsageLog.task, func.count(), func.avg(UsageLog.latency_s), func.sum(UsageLog.cost_usd),
                             func.sum(UsageLog.ok.is_(False))).group_by(UsageLog.task)).all()
    return [{"task": t, "calls": n, "avg_latency_s": round(a or 0, 3), "cost_usd": round(c or 0, 5), "failures": int(f or 0)}
            for t, n, a, c, f in rows]


@app.get("/audit")
def audit_log(limit: int = 100, db=Depends(get_db), user: str = Depends(uid)):
    rows = db.scalars(select(AuditEvent).where(AuditEvent.user_id == user).order_by(AuditEvent.id.desc()).limit(limit))
    return [{"id": a.id, "actor": a.actor, "action": a.action, "detail": a.detail, "at": a.created_at.isoformat()} for a in rows]


@app.delete("/me")
def delete_me(db=Depends(get_db), user: str = Depends(uid)):
    service.delete_all_data(db, user)
    delete_tokens(db, user)
    return {"deleted": True}
