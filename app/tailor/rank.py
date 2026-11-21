"""F4 step 3: deterministic ranking and page budget. AI never ranks or counts; code does."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from ..schemas import JDParse
from ..skills import norm_skills
from .jd import all_skills
from .retrieval import retrieve

W_RETRIEVAL, W_COVERAGE, W_RECENCY, W_EVIDENCE = 0.40, 0.35, 0.10, 0.15


@dataclass
class Ranked:
    entry_id: int
    score: float
    covered: list[str]
    parts: dict = field(default_factory=dict)


def _year(s: str | None) -> int | None:
    return int(s[:4]) if s else None


def recency(e, now_year: int | None = None) -> float:
    now_year = now_year or dt.date.today().year
    y = _year(e.end) or now_year
    return max(0.0, 1.0 - (now_year - y) / 6.0)


def evidence_strength(e) -> float:
    s = 0.0
    s += 0.4 if e.impact else 0.0
    s += 0.3 if e.role else 0.0
    s += 0.3 if e.url or e.evidence else 0.0
    return s


def rank_entries(jd: JDParse, jd_text: str, entries: list, method: str = "hybrid") -> tuple[list[Ranked], list[str]]:
    """Returns (ranked entries, gap list). Gaps are requirement skills no entry supports."""
    must = norm_skills([s for r in jd.requirements if r.priority == "must" for s in r.skills])
    wanted = all_skills(jd)
    ret = dict(retrieve(jd_text, entries, method))
    top = max(ret.values()) if ret else 1.0
    out = []
    by_id = {e.id: e for e in entries}
    for eid, e in by_id.items():
        stack = {s.lower() for s in (e.tech_stack or [])}
        covered = [s for s in wanted if s.lower() in stack]
        cov = len(covered) / len(wanted) if wanted else 0.0
        must_cov = sum(1 for s in must if s.lower() in stack) / len(must) if must else cov
        parts = {"retrieval": (ret.get(eid, 0.0) / top) if top else 0.0, "coverage": 0.5 * cov + 0.5 * must_cov,
                 "recency": recency(e), "evidence": evidence_strength(e)}
        score = (W_RETRIEVAL * parts["retrieval"] + W_COVERAGE * parts["coverage"]
                 + W_RECENCY * parts["recency"] + W_EVIDENCE * parts["evidence"])
        out.append(Ranked(eid, score, covered, parts))
    out.sort(key=lambda r: -r.score)
    supported = {s.lower() for e in entries for s in (e.tech_stack or [])}
    gaps = [s for s in wanted if s.lower() not in supported]
    return out, gaps


def select_within_budget(ranked: list[Ranked], max_entries: int = 6, min_score: float = 0.15) -> list[Ranked]:
    return [r for r in ranked if r.score >= min_score][:max_entries]
