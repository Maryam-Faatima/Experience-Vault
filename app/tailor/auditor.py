"""F5: groundedness audit. Every bullet is checked against the vault records it cites.

Layers (Section III of the proposal):
 (i)  by code: cited IDs exist; every number, technology and year in the bullet appears in the cited records;
 (ii) by code: role-verb strength lexicon ("led" needs evidence of leadership; "contributed" does not);
 (iii) by an LLM judge: does the cited evidence support the whole bullet?
Labels: supported | exaggerated | unsupported. Modes: rules | llm | rules+llm (default) for the evaluation.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..llm import get_router
from ..llm.router import LLMError
from ..schemas import Bullet, JudgeOutput
from ..skills import find_skills, norm_skill

STRONG = {"led", "lead", "leading", "owned", "architected", "managed", "headed", "spearheaded", "directed",
          "founded", "oversaw", "supervised"}
LEADERSHIP_EVIDENCE = re.compile(r"\b(lead|led|leader|manager|head|founder|owner|architect|supervis|captain|president)\b", re.I)
RANK = {"supported": 0, "exaggerated": 1, "unsupported": 2}


@dataclass
class BulletAudit:
    label: str
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)  # which rule fired: id|number|tool|year|verb|judge


def evidence_text(e) -> str:
    return " ".join([e.title or "", e.role or "", e.organisation or "", e.description or "", " ".join(e.tech_stack or []),
                     " ".join(e.impact or []), e.start or "", e.end or ""])


def leadership_text(e) -> str:
    """Where leadership may legitimately be evidenced: the role, the description, the results, and (for jobs) the title.
    Not the title of a project: "Task Manager App" is a product name, not a management role."""
    parts = [e.role or "", e.description or "", " ".join(e.impact or [])]
    if e.kind == "work":
        parts.append(e.title or "")
    return " ".join(parts)


def _nums(s: str) -> list[str]:
    return [n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)?", s)]


def _worse(a: str, b: str) -> str:
    return a if RANK[a] >= RANK[b] else b


def rule_audit(b: Bullet, entries_by_id: dict) -> BulletAudit:
    ids = {b.entry_id, *[i for c in b.claims for i in c.evidence_ids]}
    bad = [i for i in ids if i not in entries_by_id]
    if bad:
        return BulletAudit("unsupported", [f"cites unknown record(s) {bad}"], ["id"])
    cited = [entries_by_id[i] for i in ids]
    ev = " ".join(evidence_text(e) for e in cited)
    lead_ev = " ".join(leadership_text(e) for e in cited)
    ev_low, ev_nums = ev.lower().replace(",", ""), set(_nums(ev))
    ev_skills = {s.lower() for e in cited for s in (e.tech_stack or [])} | {s.lower() for s in find_skills(ev)}
    label, reasons, flags = "supported", [], []

    for n in _nums(b.text):
        if n not in ev_nums:  # whole numbers only: "2" must not be accepted because "2023" contains it
            label = _worse(label, "unsupported"); reasons.append(f"number {n} not in evidence"); flags.append("number")
    for s in find_skills(b.text):
        if s.lower() not in ev_skills and s.lower() not in ev_low:
            label = _worse(label, "unsupported"); reasons.append(f"technology {s} not in evidence"); flags.append("tool")
    for c in b.claims:  # claims the writer listed itself
        if c.kind == "tool" and norm_skill(c.value).lower() not in ev_skills and c.value.lower() not in ev_low:
            label = _worse(label, "unsupported"); reasons.append(f"claimed tool {c.value} not in evidence"); flags.append("tool")
        if c.kind == "number" and not all(n in ev_nums for n in _nums(c.value)):
            label = _worse(label, "unsupported"); reasons.append(f"claimed number {c.value} not in evidence"); flags.append("number")
    for y in re.findall(r"\b(?:19|20)\d{2}\b", b.text):
        if y not in ev:
            label = _worse(label, "unsupported"); reasons.append(f"year {y} not in evidence"); flags.append("year")
    first = re.findall(r"[A-Za-z]+", b.text.lower())[:1]
    if first and first[0] in STRONG and not LEADERSHIP_EVIDENCE.search(lead_ev):
        label = _worse(label, "exaggerated"); reasons.append(f"verb '{first[0]}' implies leadership not in evidence"); flags.append("verb")
    return BulletAudit(label, reasons, sorted(set(flags)))


JUDGE_SYSTEM = (
    "You audit CV bullets against evidence. For each bullet decide: 'supported' (every statement follows from the "
    "evidence), 'exaggerated' (overstates role, scale or impact) or 'unsupported' (adds facts not in the evidence). "
    'Return JSON: {"judgements":[{"label":"supported|exaggerated|unsupported","reason":""}]} with one item per bullet, in order.'
)


def llm_audit(bullets: list[Bullet], entries_by_id: dict) -> list[BulletAudit]:
    blocks = []
    for i, b in enumerate(bullets, start=1):
        e = entries_by_id.get(b.entry_id)
        blocks.append(f"BULLET {i}: {b.text}\nEVIDENCE {i}: {evidence_text(e) if e else '(none)'}")
    out = get_router().complete_json("audit_judge", JUDGE_SYSTEM, "\n\n".join(blocks), JudgeOutput)
    if len(out.judgements) != len(bullets):
        raise LLMError("judge returned wrong number of judgements")
    return [BulletAudit(j.label, [j.reason] if j.reason else [], ["judge"] if j.label != "supported" else [])
            for j in out.judgements]


def audit_bullets(bullets: list[Bullet], entries_by_id: dict, mode: str = "rules+llm") -> list[BulletAudit]:
    rules = [rule_audit(b, entries_by_id) for b in bullets] if mode in ("rules", "rules+llm") else None
    judged = None
    if mode in ("llm", "rules+llm") and bullets:
        try:
            judged = llm_audit(bullets, entries_by_id)
        except LLMError:
            if mode == "llm":
                raise
            judged = None  # rules still protect us; the UI notes that the semantic check was unavailable
    out = []
    for i, b in enumerate(bullets):
        r = rules[i] if rules else BulletAudit("supported")
        if judged:
            j = judged[i]
            r = BulletAudit(_worse(r.label, j.label), r.reasons + j.reasons, sorted(set(r.flags + j.flags)))
        out.append(r)
    return out
