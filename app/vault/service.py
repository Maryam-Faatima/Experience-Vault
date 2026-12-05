"""Vault operations: staged import, duplicate proposals, merges, user edits, data deletion."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select, delete

from ..db import (ApprovalRequest, ArtefactVersion, AuditEvent, Conflict, Entry, EvidenceLink, Source, UsageLog,
                  audit)
from ..embeddings import embed
from ..ingest.extract import missing_fields
from ..ingest.parse import sha256
from ..llm import get_router
from ..schemas import ExtractedEntry
from .dedup import entry_text, find_matches

EDITABLE = {"title", "kind", "section", "role", "organisation", "start", "end", "url", "description", "tech_stack", "impact"}


def add_source(db, user_id: str, kind: str, name: str, text: str, raw: bytes | None = None) -> Source:
    src = Source(user_id=user_id, kind=kind, name=name, sha256=sha256(raw if raw is not None else text.encode()), text=text)
    db.add(src)
    db.flush()
    audit(db, user_id, "user", "source_added", source_id=src.id, kind=kind, name=name)
    db.commit()  # release the SQLite write lock before the model call logs usage in its own session
    return src


def _model_name() -> str:
    try:
        return get_router().primary.model
    except Exception:
        return ""


def stage_import(db, user_id: str, source: Source, extracted: list[tuple[ExtractedEntry, list[str], list[str]]],
                 method: str = "llm", dedup_mode: str = "full") -> list[dict]:
    """Create pending entries from an extraction and propose duplicates/conflicts.

    Returns one dict per incoming entry: {entry_id, status: new|merged|duplicate|conflict, match_id, conflicts}.
    Exact duplicates without conflicts are merged automatically (logged); anything else waits for the user.
    """
    existing = list(db.scalars(select(Entry).where(Entry.user_id == user_id, Entry.status == "confirmed")))
    vecs = embed([entry_text(e) for e, _, _ in extracted]) if extracted else []
    results = []
    for (e, miss, rejected), vec in zip(extracted, vecs):
        row = Entry(user_id=user_id, kind=e.kind, section=e.section, title=e.title, role=e.role, organisation=e.organisation,
                    start=e.start, end=e.end, url=e.url, description=e.description, tech_stack=e.tech_stack,
                    impact=e.impact, missing=miss, embedding=vec, status="pending")
        db.add(row)
        db.flush()
        db.add(EvidenceLink(entry_id=row.id, source_id=source.id, field="*", span=e.span, method=method,
                            model=_model_name() if method == "llm" else None))
        matches = find_matches(row, existing, vec, mode=dedup_mode)
        status, match_id, conflicts = "new", None, []
        if matches:
            m = matches[0]
            match_id, conflicts = m.entry_id, m.conflicts
            if m.label == "same" and not conflicts and m.how == "key":
                merge(db, user_id, m.entry_id, row.id, {})
                status = "merged"
            elif m.label == "same":
                status = "conflict" if conflicts else "duplicate"
                for f in conflicts:
                    old = db.get(Entry, m.entry_id)
                    db.add(Conflict(user_id=user_id, entry_id=old.id, other_entry_id=row.id, field=f,
                                    value_a=str(getattr(old, f)), value_b=str(getattr(row, f))))
            else:
                status = "related"
        results.append({"entry_id": row.id, "status": status, "match_id": match_id, "conflicts": conflicts,
                        "missing": miss, "rejected_impact": rejected})
    audit(db, user_id, "system", "import_staged", source_id=source.id, n=len(results))
    db.commit()
    return results


def confirm_entry(db, user_id: str, entry_id: int) -> Entry:
    e = db.get(Entry, entry_id)
    if not e or e.user_id != user_id:
        raise KeyError(entry_id)
    e.status = "confirmed"
    e.missing = _missing_now(e)
    e.embedding = embed([entry_text(e)])[0]
    audit(db, user_id, "user", "entry_confirmed", entry_id=e.id)
    db.commit()
    return e


def _missing_now(e: Entry) -> list[str]:
    return missing_fields(ExtractedEntry.model_construct(
        title=e.title, kind=e.kind, section=e.section, role=e.role, organisation=e.organisation, start=e.start, end=e.end,
        url=e.url, description=e.description, tech_stack=e.tech_stack, impact=e.impact, span=None))


def update_entry(db, user_id: str, entry_id: int, fields: dict) -> Entry:
    e = db.get(Entry, entry_id)
    if not e or e.user_id != user_id:
        raise KeyError(entry_id)
    for k, v in fields.items():
        if k in EDITABLE:
            old = getattr(e, k)
            setattr(e, k, v)
            db.add(EvidenceLink(entry_id=e.id, source_id=_user_source(db, user_id).id, field=k,
                                value=f"{old!r} -> {v!r}", method="user_edit"))
    e.missing = _missing_now(e)
    audit(db, user_id, "user", "entry_edited", entry_id=e.id, fields=list(fields))
    db.commit()
    return e


def delete_entry(db, user_id: str, entry_id: int) -> None:
    """Remove one entry with its evidence links and any conflicts that mention it."""
    e = db.get(Entry, entry_id)
    if not e or e.user_id != user_id:
        raise KeyError(entry_id)
    title = e.title
    db.execute(delete(Conflict).where((Conflict.entry_id == entry_id) | (Conflict.other_entry_id == entry_id)))
    db.execute(delete(EvidenceLink).where(EvidenceLink.entry_id == entry_id))
    db.delete(e)
    audit(db, user_id, "user", "entry_deleted", entry_id=entry_id, title=title)
    db.commit()


def _user_source(db, user_id: str) -> Source:
    s = db.scalar(select(Source).where(Source.user_id == user_id, Source.kind == "text", Source.name == "user edits"))
    return s or add_source(db, user_id, "text", "user edits", "manual edits")


def merge(db, user_id: str, keep_id: int, incoming_id: int, resolutions: dict[str, str]) -> Entry:
    """Merge `incoming` into `keep`. resolutions maps a conflicting field to 'a' (keep existing) or 'b' (take incoming).
    Both sources stay as provenance; the dropped value is kept in an evidence link, nothing is lost silently."""
    keep, inc = db.get(Entry, keep_id), db.get(Entry, incoming_id)
    if not keep or not inc or keep.user_id != user_id or inc.user_id != user_id:
        raise KeyError("entry")
    for f, which in resolutions.items():
        if f in EDITABLE and which == "b":
            db.add(EvidenceLink(entry_id=keep.id, source_id=_any_source(db, inc), field=f,
                                value=f"replaced {getattr(keep, f)!r} with {getattr(inc, f)!r}", method="merge"))
            setattr(keep, f, getattr(inc, f))
    for conf in db.scalars(select(Conflict).where(Conflict.entry_id == keep.id, Conflict.other_entry_id == inc.id)):
        conf.resolution = resolutions.get(conf.field, "a")
    keep.tech_stack = sorted(set(keep.tech_stack or []) | set(inc.tech_stack or []))
    keep.impact = list(dict.fromkeys((keep.impact or []) + (inc.impact or [])))
    if len(inc.description or "") > len(keep.description or ""):
        keep.description = inc.description
    for fld in ("role", "organisation", "start", "end", "url"):
        if not getattr(keep, fld) and getattr(inc, fld):
            setattr(keep, fld, getattr(inc, fld))
    for ev in list(inc.evidence):
        ev.entry_id = keep.id
    keep.missing = _missing_now(keep)
    keep.embedding = embed([entry_text(keep)])[0]
    db.flush()
    db.refresh(inc)
    db.delete(inc)
    audit(db, user_id, "user" if resolutions else "system", "entries_merged", keep=keep.id, incoming=incoming_id,
          resolutions=resolutions)
    db.commit()
    return keep


def _any_source(db, e: Entry) -> int:
    return e.evidence[0].source_id if e.evidence else _user_source(db, e.user_id).id


def list_entries(db, user_id: str, status: Optional[str] = None) -> list[Entry]:
    q = select(Entry).where(Entry.user_id == user_id)
    if status:
        q = q.where(Entry.status == status)
    return list(db.scalars(q.order_by(Entry.id)))


def delete_all_data(db, user_id: str):
    ids = [e.id for e in list_entries(db, user_id)]
    if ids:
        db.execute(delete(EvidenceLink).where(EvidenceLink.entry_id.in_(ids)))
    # Everything the product stores about the user: vault, generated CVs and platform texts, approval drafts (they hold
    # diffs and article text), model-call rows and the audit log. Only one audit line remains, saying that it happened.
    for model in (Conflict, Entry, Source, ArtefactVersion, ApprovalRequest, UsageLog, AuditEvent):
        db.execute(delete(model).where(model.user_id == user_id))
    audit(db, user_id, "user", "all_data_deleted")
    db.commit()
