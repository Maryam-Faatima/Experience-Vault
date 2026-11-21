"""Shared helpers for the evaluation scripts: data loading, metrics, latency/cost from the usage log."""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path
from types import SimpleNamespace

DATA = Path(__file__).parent / "data"
RESULTS = Path(__file__).parent / "results"


def load(name: str, split: str = "test") -> list[dict]:
    rows = [json.loads(l) for l in open(DATA / name)]
    return [r for r in rows if r["split"] == split] if split else rows


def save(name: str, obj: dict):
    RESULTS.mkdir(exist_ok=True)
    json.dump(obj, open(RESULTS / name, "w"), indent=2, default=str)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def macro_f1(y_true: list, y_pred: list) -> float:
    labels = sorted(set(y_true) | set(y_pred))
    fs = []
    for l in labels:
        tp = sum(1 for a, b in zip(y_true, y_pred) if a == l and b == l)
        fp = sum(1 for a, b in zip(y_true, y_pred) if a != l and b == l)
        fn = sum(1 for a, b in zip(y_true, y_pred) if a == l and b != l)
        fs.append(prf(tp, fp, fn)["f1"])
    return round(sum(fs) / len(fs), 4)


def ndcg_at_k(ranked_ids: list, relevant: set, k: int = 5) -> float:
    dcg = sum(1.0 / math.log2(i + 2) for i, x in enumerate(ranked_ids[:k]) if x in relevant)
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return dcg / ideal if ideal else 0.0


def recall_at_k(ranked_ids: list, relevant: set, k: int = 5) -> float:
    return len(set(ranked_ids[:k]) & relevant) / len(relevant) if relevant else 0.0


def mrr(ranked_ids: list, relevant: set) -> float:
    for i, x in enumerate(ranked_ids, start=1):
        if x in relevant:
            return 1.0 / i
    return 0.0


def entry_obj(d: dict, idv=None) -> SimpleNamespace:
    """Plain object with the attributes the app code reads from an Entry."""
    return SimpleNamespace(
        id=idv if idv is not None else d.get("id", -1), kind=d.get("kind", "project"), title=d["title"], role=d.get("role"),
        organisation=d.get("organisation"), start=d.get("start"), end=d.get("end"), url=d.get("url"),
        description=d.get("description", ""), tech_stack=list(d.get("tech_stack", [])), impact=list(d.get("impact", [])),
        embedding=None, evidence=[], status="confirmed", missing=[])


class UsageWatch:
    """Reads latency and cost for LLM calls made between start() and stop() from the usage log."""

    def __init__(self):
        from app.db import UsageLog, session
        self.UsageLog, self.session = UsageLog, session
        with session() as db:
            last = db.query(UsageLog).order_by(UsageLog.id.desc()).first()
        self.start_id = last.id if last else 0

    def summary(self, n_requests: int | None = None) -> dict:
        with self.session() as db:
            rows = db.query(self.UsageLog).filter(self.UsageLog.id > self.start_id).all()
        if not rows:
            return {"llm_calls": 0}
        lat = sorted(r.latency_s for r in rows)
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
        cost = sum(r.cost_usd for r in rows)
        out = {"llm_calls": len(rows), "latency_p50_s": round(statistics.median(lat), 3), "latency_p95_s": round(p95, 3),
               "total_cost_usd": round(cost, 5), "failed_calls": sum(1 for r in rows if not r.ok),
               "fallback_calls": sum(1 for r in rows if r.fallback_used),
               "models": sorted({f"{r.provider}:{r.model}" for r in rows})}
        if n_requests:
            out["cost_per_request_usd"] = round(cost / n_requests, 6)
        return out
