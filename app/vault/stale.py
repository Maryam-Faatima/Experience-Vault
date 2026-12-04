"""F9: staleness alerts. Deterministic, no model call.

A generated CV goes stale when the vault changes after it was made: an entry was added or edited later, so the
CV may be missing something the user now has. For every recent CV this reports the entries that are newer than the
CV and are not on it, whether they match the job the CV was written for, and a specific suggested update.
"""
from __future__ import annotations

from sqlalchemy import select

from ..db import ArtefactVersion
from ..skills import find_skills, norm_skills
from ..tailor.retrieval import retrieve
from . import service

MAX_CVS = 10
TOP_K = 5


def _on_cv(content: dict) -> set[int]:
    ids: set[int] = set()
    for key in ("sections", "education", "certificates"):
        for item in content.get(key) or []:
            if isinstance(item, dict) and item.get("entry_id") is not None:
                ids.add(int(item["entry_id"]))
    return ids


def _job_label(target: str) -> str:
    first = (target or "").strip().splitlines()[0] if (target or "").strip() else "this job"
    return first[:70] + ("..." if len(first) > 70 else "")


def stale_report(db, user_id: str) -> list[dict]:
    """One item per CV that has newer, missing vault entries. CVs that are up to date are not listed."""
    entries = service.list_entries(db, user_id, "confirmed")
    if not entries:
        return []
    cvs = list(db.scalars(select(ArtefactVersion).where(ArtefactVersion.user_id == user_id, ArtefactVersion.kind == "cv")
                          .order_by(ArtefactVersion.id.desc()).limit(MAX_CVS)))
    out = []
    for cv in cvs:
        content = cv.content or {}
        on_cv = _on_cv(content)
        newer = [e for e in entries if e.id not in on_cv and (e.updated_at or e.created_at) and
                 (e.updated_at or e.created_at) > cv.created_at]
        if not newer:
            continue
        jd = cv.target or ""
        want = {s.lower() for s in norm_skills(find_skills(jd))}
        try:
            top = {eid for eid, _ in retrieve(jd, entries, "hybrid")[:TOP_K]} if jd.strip() else set()
        except Exception:  # retrieval problems must never break the report
            top = set()
        items = []
        for e in newer:
            matched = sorted({s for s in (e.tech_stack or []) if s.lower() in want}, key=str.lower)
            relevant = bool(matched) or e.id in top
            changed = (e.updated_at or e.created_at) > e.created_at and e.created_at <= cv.created_at
            reason = "edited after this CV was made" if changed else "added after this CV was made"
            if matched:
                tip = f"Add \"{e.title}\": it uses {', '.join(matched)}, which this job asks for."
            elif relevant:
                tip = f"Consider adding \"{e.title}\": it is one of the best matches for this job."
            else:
                tip = f"\"{e.title}\" is new but does not match this job; leave it out unless you want it."
            items.append({"entry_id": e.id, "title": e.title, "reason": reason, "relevant_to_job": relevant,
                          "matched_skills": matched, "suggestion": tip})
        items.sort(key=lambda i: (not i["relevant_to_job"], i["title"].lower()))
        n_rel = sum(1 for i in items if i["relevant_to_job"])
        out.append({"version_id": cv.id, "job": _job_label(jd), "created_at": cv.created_at.isoformat(),
                    "new_entries": items, "relevant_count": n_rel,
                    "summary": (f"{n_rel} of {len(items)} newer entries match this job; regenerate the CV to include them."
                                if n_rel else f"{len(items)} newer entries, none matching this job.")})
    out.sort(key=lambda r: (-r["relevant_count"], -r["version_id"]))
    return out
