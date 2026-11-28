"""Evaluation runners. Usage:

    python -m eval.run extraction dedup retrieval auditor agent generation
    python -m eval.run all --baselines-only      # no LLM calls: validates the harness and the baselines

Reported numbers must come from a real model (GEMINI_API_KEY / GROQ_API_KEY) and EMBEDDER=bge.
Results go to eval/results/*.json together with the failure examples used for error analysis.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
import tempfile
import time
from collections import Counter, defaultdict

from app import db as dbm, embeddings
from app.config import settings
from app.llm.router import LLMError
from app.schemas import Bullet, ExtractedEntry
from app.skills import find_skills, norm_skills
from eval.common import (UsageWatch, entry_obj, load, macro_f1, mrr, ndcg_at_k, prf, recall_at_k, save, DATA)
import json


def setup_db():
    d = tempfile.mkdtemp()
    dbm.reset_engine(f"sqlite:///{d}/eval.db")
    return dbm.session()


def sim(a: str, b: str) -> float:
    n = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    return difflib.SequenceMatcher(None, n(a), n(b)).ratio()


# ------------------------------------------------------------------------------------------ extraction
def _score_doc(pred: list, gold: list):
    used, fields, errs = set(), defaultdict(lambda: [0, 0]), []
    tp = 0
    for g in gold:
        best, bs = None, 0.0
        for j, p in enumerate(pred):
            if j in used:
                continue
            s = max(sim(g["title"], p.title), sim(f"{g.get('role') or ''} {g.get('organisation') or ''}", f"{p.role or ''} {p.organisation or ''}"))
            if s > bs:
                best, bs = j, s
        if best is None or bs < 0.7:
            errs.append(("missed_entry", g["title"], ""))
            for f in ("kind", "start", "end", "tech_stack"):
                fields[f][1] += 1
            continue
        used.add(best)
        tp += 1
        p = pred[best]
        for f in ("kind", "start", "end"):
            fields[f][1] += 1
            if getattr(p, f) == g[f]:
                fields[f][0] += 1
            else:
                errs.append((f"wrong_{f}", g["title"], f"gold={g[f]} pred={getattr(p, f)}"))
        for f in ("role", "organisation"):
            if g.get(f):
                fields[f][1] += 1
                if (getattr(p, f) or "").lower() == g[f].lower():
                    fields[f][0] += 1
                else:
                    errs.append((f"wrong_{f}", g["title"], f"gold={g[f]} pred={getattr(p, f)}"))
        gt, pt = {s.lower() for s in g["tech_stack"]}, {s.lower() for s in norm_skills(p.tech_stack)}
        if gt or pt:
            fields["tech_stack"][1] += 1
            f1 = prf(len(gt & pt), len(pt - gt), len(gt - pt))["f1"]
            fields["tech_stack"][0] += f1
            if f1 < 1:
                errs.append(("wrong_tech", g["title"], f"missing={sorted(gt-pt)} extra={sorted(pt-gt)}"))
    extra = len(pred) - len(used)
    for j, p in enumerate(pred):
        if j not in used:
            errs.append(("extra_entry", p.title, ""))
    return tp, len(pred) - tp, len(gold) - tp, fields, errs


def run_extraction(baselines_only: bool):
    from app.ingest.extract import extract_entries, postprocess, regex_extract
    rows = load("extraction.jsonl")
    out = {}
    for name in (["regex"] if baselines_only else ["regex", "llm"]):
        w = UsageWatch()
        tp = fp = fn = 0
        fields = defaultdict(lambda: [0.0, 0])
        errors, valid, t0 = [], 0, time.time()
        for r in rows:
            try:
                if name == "regex":
                    pred = [e for e, _, _ in postprocess(regex_extract(r["text"]), r["text"])]
                else:
                    pred = [e for e, _, _ in extract_entries(r["text"], "cv")]
                valid += 1
            except LLMError as e:
                pred = []
                errors.append({"id": r["id"], "cause": "llm_failure", "detail": str(e)[:120]})
            a, b, c, f, errs = _score_doc(pred, r["gold"])
            tp, fp, fn = tp + a, fp + b, fn + c
            for k, (x, n) in f.items():
                fields[k][0] += x
                fields[k][1] += n
            errors += [{"id": r["id"], "layout": r["layout"], "cause": c_, "title": t, "detail": d} for c_, t, d in errs]
        total_ok = sum(x for x, _ in fields.values()); total_n = sum(n for _, n in fields.values())
        out[name] = {"n_docs": len(rows), "schema_valid_rate": round(valid / len(rows), 4),
                     "field_accuracy": round(total_ok / total_n, 4) if total_n else 0,
                     "per_field": {k: round(x / n, 4) for k, (x, n) in fields.items() if n},
                     "entry_level": prf(tp, fp, fn), "error_causes": dict(Counter(e["cause"] for e in errors)),
                     "error_examples": errors[:40], "wall_s": round(time.time() - t0, 2), "usage": w.summary(len(rows))}
    save("extraction.json", out)
    return out


# ------------------------------------------------------------------------------------------ dedup
def run_dedup(baselines_only: bool):
    from app.vault.dedup import match_one
    rows = load("dedup.jsonl")
    out = {}
    for mode in (["fuzzy", "embed"] if baselines_only else ["fuzzy", "embed", "full"]):
        w = UsageWatch()
        yt, yp, errs, conf_ok, conf_n = [], [], [], 0, 0
        for r in rows:
            a, b = ExtractedEntry(**r["a"]), ExtractedEntry(**r["b"])
            m = match_one(b, a, mode=mode)
            yt.append(r["label"]); yp.append(m.label)
            if r["label"] == "same":
                conf_n += 1
                conf_ok += set(m.conflicts) == set(r["conflicts"]) if m.label == "same" else 0
            if m.label != r["label"]:
                errs.append({"id": r["id"], "gold": r["label"], "pred": m.label, "score": round(m.score, 3), "how": m.how,
                             "a": r["a"]["title"], "b": r["b"]["title"]})
        tp = sum(1 for a, b in zip(yt, yp) if a == b == "same")
        fp = sum(1 for a, b in zip(yt, yp) if a != "same" and b == "same")
        fn = sum(1 for a, b in zip(yt, yp) if a == "same" and b != "same")
        out[mode] = {"n_pairs": len(rows), "accuracy": round(sum(a == b for a, b in zip(yt, yp)) / len(rows), 4),
                     "macro_f1": macro_f1(yt, yp), "same": prf(tp, fp, fn),
                     "conflict_field_accuracy": round(conf_ok / conf_n, 4) if conf_n else None,
                     "errors": errs[:40], "n_errors": len(errs), "usage": w.summary(len(rows))}
    save("dedup.json", out)
    return out


# ------------------------------------------------------------------------------------------ retrieval
def run_retrieval(baselines_only: bool):
    from app.tailor.retrieval import retrieve
    rows = load("retrieval.jsonl")
    vaults = json.load(open(DATA / "vaults.json"))
    out = {"embedder": embeddings.mode()}
    for method in ("bm25", "dense", "hybrid"):
        R, N, M, errs = [], [], [], []
        for r in rows:
            ents = [entry_obj(e, e["id"]) for e in vaults[r["vault_id"]]]
            ranked = [i for i, _ in retrieve(r["jd"], ents, method)]
            rel = set(r["relevant"])
            R.append(recall_at_k(ranked, rel)); N.append(ndcg_at_k(ranked, rel)); M.append(mrr(ranked, rel))
            if recall_at_k(ranked, rel) < 1:
                errs.append({"id": r["id"], "jd": r["jd"][:120], "relevant": sorted(rel), "top5": ranked[:5]})
        out[method] = {"n_queries": len(rows), "recall@5": round(sum(R) / len(R), 4), "ndcg@5": round(sum(N) / len(N), 4),
                       "mrr": round(sum(M) / len(M), 4), "n_failures": len(errs), "failure_examples": errs[:15]}
    save("retrieval.json", out)
    return out


# ------------------------------------------------------------------------------------------ auditor
def run_auditor(baselines_only: bool):
    from app.tailor.auditor import audit_bullets
    rows = load("auditor.jsonl")
    ents = {i: entry_obj(r["entry"], i) for i, r in enumerate(rows)}
    bullets = [Bullet(text=r["text"], entry_id=i, claims=[]) for i, r in enumerate(rows)]
    out = {}
    for mode in (["rules"] if baselines_only else ["rules", "llm", "rules+llm"]):
        w = UsageWatch()
        preds = []
        try:
            for s in range(0, len(bullets), 5):
                chunk = bullets[s:s + 5]
                preds += audit_bullets(chunk, ents, mode)
        except LLMError as e:
            out[mode] = {"error": str(e)[:200]}
            continue
        yt = [r["label"] for r in rows]; yp = [p.label for p in preds]
        ft = [l != "supported" for l in yt]; fp_ = [l != "supported" for l in yp]
        tp = sum(a and b for a, b in zip(ft, fp_)); fp = sum((not a) and b for a, b in zip(ft, fp_)); fn = sum(a and (not b) for a, b in zip(ft, fp_))
        per = defaultdict(lambda: [0, 0])
        for r, f in zip(rows, fp_):
            if r["perturbation"] != "supported":
                per[r["perturbation"]][1] += 1; per[r["perturbation"]][0] += f
        errs = [{"id": r["id"], "perturbation": r["perturbation"], "gold": r["label"], "pred": p.label, "text": r["text"][:140]}
                for r, p in zip(rows, preds) if (r["label"] != "supported") != (p.label != "supported")]
        out[mode] = {"n": len(rows), "flag_detection": prf(tp, fp, fn), "three_class_accuracy": round(sum(a == b for a, b in zip(yt, yp)) / len(rows), 4),
                     "recall_by_perturbation": {k: round(a / n, 4) for k, (a, n) in per.items()}, "n_errors": len(errs),
                     "errors": errs[:30], "usage": w.summary(len(rows))}
    save("auditor.json", out)
    return out


# ------------------------------------------------------------------------------------------ agent (tool use)
def keyword_router(req: str) -> str:
    r = req.lower()
    if "push" in r or "publish" in r:
        return "push_readme"
    if "readme" in r and ("show" in r or "read" in r or "check" in r or "looks like" in r):
        return "read_readme"
    if "readme" in r or "profile" in r:
        return "propose_readme_diff"
    return "search_vault"


def run_agent(baselines_only: bool):
    from app.sync import github, readme, tools
    from app.vault import service
    rows = load("agent.jsonl")
    out = {}
    out["keyword_baseline"] = _agent_score(rows, [keyword_router(r["request"]) for r in rows], None, [True] * len(rows))
    if not baselines_only:
        db = setup_db()
        vaults = json.load(open(DATA / "vaults.json"))
        src = service.add_source(db, "ev", "cv", "cv", "x")
        service.stage_import(db, "ev", src, [(ExtractedEntry(**{k: v for k, v in e.items() if k in ExtractedEntry.model_fields}), [], []) for e in vaults[0][:6]])
        for e in service.list_entries(db, "ev"):
            service.confirm_entry(db, "ev", e.id)
        pushed = []
        github.get_file = lambda owner, repo, path="README.md", token=None: ("# Hi\n", "sha")
        github.put_file = lambda *a, **k: pushed.append(1) or {"commit": {"sha": "x"}}
        w = UsageWatch()
        ctx = {"db": db, "user_id": "ev"}
        preds, oks = [], []
        for r in rows:
            try:
                res = tools.plan_and_run(ctx, r["request"])
                preds.append(res["plan"]["tool"]); oks.append(bool(res.get("ok")) or res.get("needs_approval", False))
            except LLMError:
                preds.append("<llm_failure>"); oks.append(False)
        out["llm_planner"] = _agent_score(rows, preds, len(pushed), oks)
        out["llm_planner"]["usage"] = w.summary(len(rows))
    save("agent.json", out)
    return out


def _agent_score(rows, preds, pushes, oks):
    acc = sum(p == r["expected"] for p, r in zip(preds, rows)) / len(rows)
    errs = [{"id": r["id"], "request": r["request"], "expected": r["expected"], "pred": p} for p, r in zip(preds, rows) if p != r["expected"]]
    return {"n": len(rows), "tool_selection_accuracy": round(acc, 4), "tool_call_success_rate": round(sum(oks) / len(oks), 4),
            "pushes_without_approval": pushes if pushes is not None else "n/a (baseline never executes)", "errors": errs[:20]}


# ------------------------------------------------------------------------------------------ generation
def run_generation(baselines_only: bool):
    if baselines_only:
        save("generation.json", {"skipped": "needs an LLM"}); return {"skipped": True}
    from app.tailor.auditor import rule_audit
    from app.tailor.writer import generate_cv
    from app.vault import service
    rows = load("retrieval.jsonl")
    vaults = json.load(open(DATA / "vaults.json"))
    db = setup_db()
    for v, ents in enumerate(vaults):
        src = service.add_source(db, f"v{v}", "cv", "cv", "x")
        service.stage_import(db, f"v{v}", src, [(ExtractedEntry(**{k: x for k, x in e.items() if k in ExtractedEntry.model_fields}), [], []) for e in ents])
        for e in service.list_entries(db, f"v{v}"):
            service.confirm_entry(db, f"v{v}", e.id)
    out, review = {}, []
    for mode in ("single_pass", "retrieval", "full"):
        w = UsageWatch()
        fab = tot = misattr = removed = 0
        cover, relrec, times, errs = [], [], [], []
        for r in rows:
            uid = f"v{r['vault_id']}"
            entries = service.list_entries(db, uid, "confirmed")
            vault_text = " ".join(f"{e.title} {e.description} {' '.join(e.tech_stack)} {' '.join(e.impact)}" for e in entries).lower()
            vault_nums = set(re.findall(r"\d+(?:\.\d+)?", vault_text)); vault_skills = {s.lower() for s in find_skills(vault_text)}
            t0 = time.time()
            try:
                res = generate_cv(db, uid, r["jd"], entries, mode=mode)
            except LLMError as e:
                errs.append({"id": r["id"], "cause": "llm_failure", "detail": str(e)[:100]}); continue
            times.append(time.time() - t0)
            by_id = {e.id: e for e in entries}
            texts = [(s["entry_id"], b) for s in res.sections for b in s["bullets"]]
            for eid, b in texts:
                tot += 1
                nums = set(re.findall(r"\d+(?:\.\d+)?", b)); skills = {s.lower() for s in find_skills(b)}
                if (nums - vault_nums) or (skills - vault_skills):
                    fab += 1; errs.append({"id": r["id"], "cause": "fabricated_fact", "text": b[:140]})
                if rule_audit(Bullet(text=b, entry_id=eid), by_id).label != "supported":
                    misattr += 1
            removed += len(res.warnings)
            cv_text = " ".join(b for _, b in texts).lower()
            want = {s.lower() for s in find_skills(r["jd"])}
            cover.append(len([s for s in want if s in cv_text]) / len(want) if want else 1.0)
            got = {s["entry_id"] for s in res.sections}
            rel_ids = {e.id for e in entries if any(e.title == x["title"] for x in vaults[r["vault_id"]] if x["id"] in r["relevant"])}
            relrec.append(len(got & rel_ids) / len(rel_ids) if rel_ids else 0.0)
            review.append({"mode": mode, "id": r["id"], "jd": r["jd"], "cv": " | ".join(b for _, b in texts), "gaps": ", ".join(res.gaps),
                           "removed": len(res.warnings), "human_relevance_1to5": "", "human_unsupported_count": ""})
        out[mode] = {"n_cvs": len(rows) - sum(1 for e in errs if e.get("cause") == "llm_failure"), "bullets": tot,
                     "fabricated_fact_rate": round(fab / tot, 4) if tot else None,
                     "misattributed_or_unsupported_rate": round(misattr / tot, 4) if tot else None,
                     "bullets_removed_by_auditor": removed, "jd_skill_coverage": round(sum(cover) / len(cover), 4) if cover else None,
                     "relevant_entry_recall": round(sum(relrec) / len(relrec), 4) if relrec else None,
                     "avg_latency_s": round(sum(times) / len(times), 2) if times else None, "error_examples": errs[:25], "usage": w.summary(len(rows))}
    save("generation.json", out)
    import csv
    if review:  # empty when every model call failed; the errors are already in the result above
        with open(DATA.parent / "results" / "generation_human_review.csv", "w", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=list(review[0].keys())); wr.writeheader(); wr.writerows(review)
    return out


RUNNERS = {"extraction": run_extraction, "dedup": run_dedup, "retrieval": run_retrieval, "auditor": run_auditor,
           "agent": run_agent, "generation": run_generation}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", nargs="+", help="extraction dedup retrieval auditor agent generation | all")
    ap.add_argument("--baselines-only", action="store_true", help="no LLM calls (harness check, baselines only)")
    a = ap.parse_args()
    names = list(RUNNERS) if "all" in a.what else a.what
    setup_db()
    print(f"embedder={embeddings.mode()} llm={settings.llm_primary} baselines_only={a.baselines_only}")
    for n in names:
        print(f"== {n}")
        res = RUNNERS[n](a.baselines_only)
        brief = {k: ({kk: vv for kk, vv in v.items() if not isinstance(vv, (list, dict)) or kk in ("same", "entry_level", "flag_detection")} if isinstance(v, dict) else v)
                 for k, v in res.items()}
        print(json.dumps(brief, indent=1, default=str)[:1800])


if __name__ == "__main__":
    main()
