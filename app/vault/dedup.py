"""F2: duplicate and conflict detection.

Three steps (Section III of the proposal):
 1. blocking by deterministic keys (URL, normalised title, organisation + overlapping dates);
 2. cosine similarity of embeddings of title/description;
 3. for borderline pairs an LLM judge labels the pair same / related / different and names conflicts.

Modes (`mode=`) exist so the evaluation can compare alternatives: "fuzzy" (string match only),
"embed" (embeddings only), "full" (keys + embeddings + judge).
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Optional, Protocol

from ..config import settings
from ..embeddings import cosine, embed
from ..llm import get_router
from ..llm.router import LLMError
from ..schemas import DupJudgement


class EntryLike(Protocol):
    kind: str
    title: str
    role: Optional[str]
    organisation: Optional[str]
    start: Optional[str]
    end: Optional[str]
    url: Optional[str]
    description: str
    tech_stack: list


@dataclass
class Match:
    entry_id: int
    label: str  # same | related | different
    score: float
    how: str  # key | embedding | judge | fuzzy
    conflicts: list[str] = field(default_factory=list)


def norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def norm_url(u: Optional[str]) -> str:
    return re.sub(r"^https?://(www\.)?|/+$|\.git$", "", (u or "").strip().lower())


def entry_text(e: EntryLike) -> str:
    return (f"{e.title}. {e.role or ''} {e.organisation or ''}. {e.description} "
            f"Tech: {', '.join(e.tech_stack or [])}")


def _span(e) -> tuple[str, str]:
    return (e.start or "0000", e.end or "9999")


def dates_overlap(a, b) -> bool:
    (s1, e1), (s2, e2) = _span(a), _span(b)
    return s1 <= e2 and s2 <= e1


def field_conflicts(a: EntryLike, b: EntryLike) -> list[str]:
    """Deterministic conflicts between two entries judged to be the same experience."""
    out = []
    for f in ("start", "end", "role", "organisation"):
        va, vb = getattr(a, f), getattr(b, f)
        if va and vb and norm_title(str(va)) != norm_title(str(vb)):
            out.append(f)
    return out


def token_jaccard(a: str, b: str) -> float:
    ta, tb = set(norm_title(a).split()), set(norm_title(b).split())
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def fuzzy_score(a: EntryLike, b: EntryLike) -> float:
    return max(difflib.SequenceMatcher(None, norm_title(a.title), norm_title(b.title)).ratio(),
               token_jaccard(a.title, b.title))


JUDGE_SYSTEM = (
    "You decide whether two experience entries from a developer's records describe the SAME real experience "
    "(same project/job/course), are RELATED (different experiences that share context) or DIFFERENT. "
    "List fields whose values disagree (start, end, role, organisation, tech_stack). Use only the given text. "
    'Return JSON: {"label":"same|related|different","conflicting_fields":[],"reason":""}.'
)


def judge_pair(a: EntryLike, b: EntryLike) -> DupJudgement:
    prompt = f"ENTRY A:\n{_fmt(a)}\n\nENTRY B:\n{_fmt(b)}"
    return get_router().complete_json("dedup_judge", JUDGE_SYSTEM, prompt, DupJudgement)


def _fmt(e) -> str:
    return (f"title: {e.title}\nkind: {e.kind}\nrole: {e.role}\norganisation: {e.organisation}\n"
            f"dates: {e.start} to {e.end}\nurl: {e.url}\ntech: {', '.join(e.tech_stack or [])}\n"
            f"description: {e.description[:500]}")


def match_one(new: EntryLike, old: EntryLike, new_vec=None, old_vec=None, mode: str = "full") -> Match:
    oid = getattr(old, "id", -1)
    if mode == "fuzzy":
        s = fuzzy_score(new, old)
        label = "same" if s >= 0.8 else ("related" if s >= 0.5 else "different")
        return Match(oid, label, s, "fuzzy", field_conflicts(new, old) if label == "same" else [])

    # step 1: deterministic keys
    if norm_url(new.url) and norm_url(new.url) == norm_url(old.url):
        return Match(oid, "same", 1.0, "key", field_conflicts(new, old))
    if new.kind == old.kind and norm_title(new.title) == norm_title(old.title):
        return Match(oid, "same", 1.0, "key", field_conflicts(new, old))
    blocked = bool(new.organisation and old.organisation and
                   norm_title(new.organisation) == norm_title(old.organisation) and dates_overlap(new, old))

    # step 2: embeddings
    nv = new_vec if new_vec is not None else embed([entry_text(new)])[0]
    ov = old_vec if old_vec is not None else embed([entry_text(old)])[0]
    sim = cosine(nv, ov)
    if mode == "embed":
        label = "same" if sim >= settings.dup_high else ("related" if sim >= settings.dup_low else "different")
        return Match(oid, label, sim, "embedding", field_conflicts(new, old) if label == "same" else [])

    if sim >= settings.dup_high and new.kind == old.kind:
        return Match(oid, "same", sim, "embedding", field_conflicts(new, old))
    if sim < settings.dup_low and not blocked:
        return Match(oid, "different", sim, "embedding")

    # step 3: LLM judge for borderline pairs
    try:
        j = judge_pair(new, old)
        conf = sorted(set(j.conflicting_fields) | set(field_conflicts(new, old)))
        return Match(oid, j.label, sim, "judge", conf if j.label == "same" else [])
    except LLMError:
        # judge unavailable: never auto-merge on uncertainty, let the user decide
        return Match(oid, "related", sim, "embedding")


def find_matches(new: EntryLike, existing: list, new_vec=None, mode: str = "full") -> list[Match]:
    out = []
    for old in existing:
        m = match_one(new, old, new_vec, getattr(old, "embedding", None), mode)
        if m.label != "different":
            out.append(m)
    return sorted(out, key=lambda m: (m.label != "same", -m.score))
