"""F4 step 4 + F5 loop: writer drafts bullets with claim links, auditor checks, writer revises (max 2 rounds)."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..db import ArtefactVersion, audit as audit_log
from ..llm import get_router
from ..schemas import Bullet, JDParse, WriterOutput
from .auditor import BulletAudit, audit_bullets, evidence_text
from .jd import all_skills, parse_jd
from .rank import rank_entries, select_within_budget

WRITER_SYSTEM = (
    "You write CV bullets for a developer, using ONLY the vault records given. Rules: (1) never add a technology, "
    "number, date, employer, role or result that is not in the record you cite; (2) do not use leadership verbs "
    "(led, owned, managed, architected) unless the record shows that role; (3) start each bullet with an action verb; "
    "(4) at most 3 bullets per record; (5) emphasise what is relevant to the job, but only from the record. "
    'Return JSON: {"summary":"","bullets":[{"text":"","entry_id":0,"claims":[{"kind":"tool|number|date|role|outcome|other",'
    '"value":"","evidence_ids":[0]}]}]}. List every technology, number, date and role claim in claims with the record id.'
)


def _fmt_entry(e) -> str:
    return (f"RECORD {e.id}: {e.title} | kind={e.kind} | role={e.role} | org={e.organisation} | "
            f"{e.start}..{e.end}\n  tech: {', '.join(e.tech_stack or [])}\n  impact: {'; '.join(e.impact or [])}\n"
            f"  description: {(e.description or '')[:500]}")


def write_bullets(entries: list, jd: JDParse | None, feedback: dict[int, list[str]] | None = None,
                  task: str = "cv_write") -> WriterOutput:
    want = ", ".join(all_skills(jd)) if jd else ""
    parts = [f"JOB NEEDS (for emphasis only): {want}", "VAULT RECORDS:", *[_fmt_entry(e) for e in entries]]
    if feedback:
        parts.append("FIX THESE PROBLEMS FROM THE LAST DRAFT (rewrite only those records, stay within the evidence):")
        parts += [f"- record {eid}: " + "; ".join(r) for eid, r in feedback.items()]
    return get_router().complete_json(task, WRITER_SYSTEM, "\n".join(parts), WriterOutput)


def _plain(e) -> dict:
    """An entry copied as it is stored in the vault, for sections that need no rewriting."""
    return {"entry_id": e.id, "title": e.title, "organisation": e.organisation, "role": e.role,
            "start": e.start, "end": e.end, "url": e.url}


@dataclass
class CVResult:
    summary: str
    sections: list[dict]
    gaps: list[str]
    warnings: list[dict]
    verified_skills: list[str]
    selected: list[dict] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    education: list[dict] = field(default_factory=list)
    certificates: list[dict] = field(default_factory=list)
    awards: list[dict] = field(default_factory=list)
    extra_sections: list[dict] = field(default_factory=list)  # [{heading, items}] for the CV's own other headings
    mode: str = "full"
    rounds: int = 0
    audit_available: bool = True

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def generate_cv(db, user_id: str, jd_text: str, entries: list, mode: str = "full", retriever: str = "hybrid",
                audit_mode: str = "rules+llm", max_rounds: int = 2, max_entries: int = 6, jd: JDParse | None = None) -> CVResult:
    """mode: 'single_pass' (whole vault in prompt, no audit) | 'retrieval' (rank + write, no audit) | 'full'."""
    jd = jd or parse_jd(jd_text)
    all_entries = list(entries)
    # Education and certificates are printed as they are in the vault (no model, nothing to invent).
    # Only work, projects and other entries are ranked and rewritten into bullets.
    entries = [e for e in all_entries if e.kind not in ("education", "certificate", "award", "other")]
    ranked, gaps = rank_entries(jd, jd_text, entries, retriever) if entries else ([], [])
    if mode == "single_pass":
        chosen = list(entries)
        selected = [{"entry_id": e.id, "score": None} for e in chosen]
    else:
        sel = select_within_budget(ranked, max_entries)
        chosen = [e for r in sel for e in entries if e.id == r.entry_id]
        selected = [{"entry_id": r.entry_id, "score": round(r.score, 3), "covered": r.covered} for r in sel]
    by_id = {e.id: e for e in chosen}
    out = write_bullets(chosen, jd) if chosen else WriterOutput(summary="", bullets=[])
    bullets = list(out.bullets)
    warnings: list[dict] = []
    rounds = 0
    audits: list[BulletAudit] = [BulletAudit("supported")] * len(bullets)
    audit_ok = True
    if mode == "full":
        while True:
            audits = audit_bullets(bullets, by_id, audit_mode)
            bad = [(b, a) for b, a in zip(bullets, audits) if a.label != "supported"]
            if not bad or rounds >= max_rounds:
                break
            rounds += 1
            fb: dict[int, list[str]] = {}
            for b, a in bad:
                fb.setdefault(b.entry_id, []).append(f'"{b.text}" -> {a.label}: ' + "; ".join(a.reasons))
            redo_entries = [by_id[i] for i in fb if i in by_id]
            try:
                redo = write_bullets(redo_entries, jd, fb)
            except Exception:
                break
            keep = [b for b in bullets if b.entry_id not in fb]
            bullets = keep + list(redo.bullets)
        audits = audit_bullets(bullets, by_id, audit_mode)
        kept = []
        for b, a in zip(bullets, audits):
            if a.label == "supported":
                kept.append(b)
            else:
                warnings.append({"text": b.text, "entry_id": b.entry_id, "label": a.label, "reasons": a.reasons})
        bullets = kept
    sections = []
    for e in chosen:
        bs = [b.text for b in bullets if b.entry_id == e.id]
        if bs:
            sections.append({"entry_id": e.id, "kind": e.kind, "title": e.title, "organisation": e.organisation, "role": e.role,
                             "start": e.start, "end": e.end, "bullets": bs,
                             "claims": [c.model_dump() for b in bullets if b.entry_id == e.id for c in b.claims]})
    have = {s.lower() for e in chosen for s in (e.tech_stack or [])}
    verified = [s for s in all_skills(jd) if s.lower() in have]
    # Full skills list: the job's skills first, then every other skill found in confirmed entries.
    seen = {s.lower() for s in verified}
    skills = list(verified)
    for e in all_entries:
        for sk in (e.tech_stack or []):
            if sk.lower() not in seen:
                seen.add(sk.lower())
                skills.append(sk)
    education = [_plain(e) for e in all_entries if e.kind == "education"]
    certificates = [_plain(e) for e in all_entries if e.kind == "certificate"]
    awards = [_plain(e) for e in all_entries if e.kind == "award"]
    extra: dict[str, list[dict]] = {}
    for e in all_entries:
        if e.kind == "other":
            extra.setdefault((e.section or "Other").strip(), []).append({**_plain(e), "description": e.description or ""})
    extra_sections = [{"heading": h, "items": items} for h, items in extra.items()]
    res = CVResult(out.summary if mode != "full" or sections else "", sections, gaps, warnings, verified, selected,
                   skills, education, certificates, awards, extra_sections, mode, rounds)
    ver = ArtefactVersion(user_id=user_id, kind="cv", target=jd_text, state="AUDITED" if mode == "full" else "DRAFT",
                          content=res.as_dict())
    db.add(ver)
    audit_log(db, user_id, "system", "cv_generated", mode=mode, rounds=rounds, warnings=len(warnings), version_id=None)
    db.commit()
    res.version_id = ver.id  # type: ignore[attr-defined]
    return res
