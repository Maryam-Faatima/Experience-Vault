"""F7: profile drift report. Deterministic, no model call.

Compares what the CV says about the user with what their GitHub repositories show, and reports specifics:
  repo_skills_missing_from_cv - skills used in repo entries that no CV entry lists
  cv_skills_without_repo      - skills only the CV claims (no repo shows them)
  repos_not_on_cv             - repository entries with no CV entry of similar title
  open_conflicts              - unresolved field conflicts (e.g. different dates for the same entry)
The score is 100 minus a penalty per finding, so it falls as the profiles diverge.
"""
from __future__ import annotations

from sqlalchemy import select

from ..db import Conflict, Source
from ..skills import norm_skills, tokens
from . import service


def _kinds(db, e) -> set[str]:
    kinds = set()
    for ev in e.evidence:
        s = db.get(Source, ev.source_id)
        if s:
            kinds.add(s.kind)
    return kinds


def _similar(a: str, b: str) -> bool:
    ta, tb = set(tokens(a)), set(tokens(b))
    return bool(ta and tb) and len(ta & tb) / min(len(ta), len(tb)) >= 0.5


def drift_report(db, user_id: str) -> dict:
    entries = service.list_entries(db, user_id, "confirmed")
    cv, repo = [], []
    for e in entries:
        k = _kinds(db, e)
        if "repo" in k:
            repo.append(e)
        if "cv" in k:
            cv.append(e)
    if not cv or not repo:
        return {"comparable": False, "score": None, "findings": [],
                "summary": "Import both a CV and a GitHub account to compare them."}
    cv_sk = set(norm_skills([s for e in cv for s in (e.tech_stack or [])]))
    repo_sk = set(norm_skills([s for e in repo for s in (e.tech_stack or [])]))
    findings = []
    for s in sorted(repo_sk - cv_sk):
        findings.append({"type": "repo_skill_missing_from_cv", "skill": s,
                         "suggestion": f"Your repositories use {s} but no CV entry lists it. Add it to a relevant entry."})
    for s in sorted(cv_sk - repo_sk):
        findings.append({"type": "cv_skill_without_repo", "skill": s,
                         "suggestion": f"Only the CV claims {s}. Link a repository or certificate that shows it."})
    for r in repo:
        if not any(_similar(r.title, c.title) for c in cv):
            findings.append({"type": "repo_not_on_cv", "entry_id": r.id, "title": r.title,
                             "suggestion": f"Repository '{r.title}' is not on your CV."})
    ids = {e.id for e in entries}
    for c in db.scalars(select(Conflict).where(Conflict.user_id == user_id, Conflict.resolution.is_(None))):
        if c.entry_id in ids or c.other_entry_id in ids:
            findings.append({"type": "open_conflict", "entry_id": c.entry_id, "field": c.field,
                             "values": [c.value_a, c.value_b],
                             "suggestion": f"Sources disagree on {c.field}: '{c.value_a}' vs '{c.value_b}'. Resolve it."})
    weight = {"repo_skill_missing_from_cv": 4, "cv_skill_without_repo": 2, "repo_not_on_cv": 6, "open_conflict": 8}
    score = max(0, 100 - sum(weight[f["type"]] for f in findings))
    return {"comparable": True, "score": score, "findings": findings,
            "counts": {t: sum(1 for f in findings if f["type"] == t) for t in weight},
            "summary": f"Drift score {score}/100 with {len(findings)} finding(s)." if findings
            else "CV and GitHub agree. No drift found."}
