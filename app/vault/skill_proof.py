"""F3: evidence-verified skills. Deterministic, no model call.

Every skill an entry claims (tech_stack) is checked against the text of the sources linked to that entry.
  verified    - the skill is found in the text of at least one linked source (CV text, README, dependency file)
  self_stated - it is only in the entry's own fields (tech_stack/description), no source text mentions it
  unsupported - the entry has no evidence links at all
A skill's overall status is the strongest status of any entry that claims it.
"""
from __future__ import annotations

from ..db import Source
from ..skills import find_skills, norm_skills
from . import service

RANK = {"unsupported": 0, "self_stated": 1, "verified": 2}


def _entry_proof(db, entry, cache: dict) -> dict[str, tuple[str, str | None]]:
    """skill -> (status, source name) for one entry."""
    claimed = norm_skills(list(entry.tech_stack or []) + find_skills(entry.description or ""))
    src_ids = {ev.source_id for ev in entry.evidence}
    texts = []
    for sid in src_ids:
        if sid not in cache:
            s = db.get(Source, sid)
            cache[sid] = (s.name, set(find_skills(s.text or ""))) if s else ("?", set())
        texts.append(cache[sid])
    out = {}
    for sk in claimed:
        if not src_ids:
            out[sk] = ("unsupported", None)
            continue
        hit = next((name for name, found in texts if sk in found), None)
        out[sk] = ("verified", hit) if hit else ("self_stated", None)
    return out


def skill_proof(db, user_id: str) -> dict:
    cache: dict = {}
    skills: dict[str, dict] = {}
    for e in service.list_entries(db, user_id, "confirmed"):
        for sk, (status, src) in _entry_proof(db, e, cache).items():
            cur = skills.setdefault(sk, {"skill": sk, "status": "unsupported", "entries": [], "sources": []})
            cur["entries"].append({"entry_id": e.id, "title": e.title, "status": status})
            if src and src not in cur["sources"]:
                cur["sources"].append(src)
            if RANK[status] > RANK[cur["status"]]:
                cur["status"] = status
    items = sorted(skills.values(), key=lambda s: (RANK[s["status"]], s["skill"]))
    counts = {k: sum(1 for s in items if s["status"] == k) for k in RANK}
    total = len(items)
    return {"skills": items, "counts": counts, "total": total,
            "verified_pct": round(100 * counts["verified"] / total) if total else 0,
            "summary": (f"{counts['verified']} of {total} skills are backed by source text; "
                        f"{counts['self_stated'] + counts['unsupported']} need evidence before you list them on a CV.")
            if total else "No confirmed entries with skills yet."}
