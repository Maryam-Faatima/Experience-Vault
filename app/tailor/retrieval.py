"""F4 step 2: hybrid retrieval over vault entries (BM25 + dense, fused with reciprocal rank fusion).

Retrievers can be selected separately so the evaluation can compare them: "bm25", "dense", "hybrid".
"""
from __future__ import annotations

from typing import Sequence

import numpy as np
from rank_bm25 import BM25Okapi

from ..embeddings import cosine, embed
from ..skills import tokens
from ..vault.dedup import entry_text


def _doc(e) -> str:
    return entry_text(e) + " " + " ".join(e.impact or [])


def bm25_rank(query: str, entries: Sequence) -> list[tuple[int, float]]:
    corpus = [tokens(_doc(e)) for e in entries]
    if not any(corpus):
        return []
    bm = BM25Okapi(corpus)
    scores = bm.get_scores(tokens(query))
    order = np.argsort(-scores)
    return [(entries[i].id, float(scores[i])) for i in order]


def dense_rank(query: str, entries: Sequence) -> list[tuple[int, float]]:
    qv = embed([query])[0]
    vecs = [e.embedding if getattr(e, "embedding", None) else None for e in entries]
    missing = [i for i, v in enumerate(vecs) if v is None]
    if missing:
        for i, v in zip(missing, embed([_doc(entries[i]) for i in missing])):
            vecs[i] = v
    sims = [(entries[i].id, cosine(qv, vecs[i])) for i in range(len(entries))]
    return sorted(sims, key=lambda t: -t[1])


def rrf(rankings: list[list[tuple[int, float]]], k: int = 60) -> list[tuple[int, float]]:
    """Reciprocal rank fusion (Cormack et al., 2009)."""
    score: dict[int, float] = {}
    for r in rankings:
        for pos, (eid, _) in enumerate(r, start=1):
            score[eid] = score.get(eid, 0.0) + 1.0 / (k + pos)
    return sorted(score.items(), key=lambda t: -t[1])


def retrieve(query: str, entries: Sequence, method: str = "hybrid") -> list[tuple[int, float]]:
    if not entries:
        return []
    if method == "bm25":
        return bm25_rank(query, entries)
    if method == "dense":
        return dense_rank(query, entries)
    return rrf([bm25_rank(query, entries), dense_rank(query, entries)])
