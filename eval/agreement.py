"""Human evaluation of generated CVs: agreement between two raters.

Workflow
  1. `python -m eval.run generation` writes eval/results/generation_human_review.csv (one row per CV and arm).
  2. Copy it to generation_human_review_rater1.csv and generation_human_review_rater2.csv. Each rater works ALONE and fills
       human_relevance_1to5        1 = the CV ignores the job, 5 = the right entries and skills for this job
       human_unsupported_count     number of statements in the CV that the vault does not support (0 if none)
     (leave other columns alone; open the files with Excel or any editor; keep the CSV format)
  3. `python -m eval.agreement` prints and saves eval/results/human_eval.json
Agreement is Cohen's kappa (unweighted for the yes/no "any unsupported statement", quadratic weighted for the 1-5 relevance).
Kappa near 0 is chance, 0.6 or more is substantial, 0.8 or more is almost perfect (Landis and Koch).
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


def read(path: Path) -> dict:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {(r["mode"], str(r["id"])): r for r in csv.DictReader(f)}


def _int(v):
    try:
        return int(float(str(v).strip()))
    except (ValueError, TypeError):
        return None


def cohen_kappa(a: list, b: list, labels: list | None = None, weights: str | None = None):
    """Cohen's kappa; weights None (exact match) or 'quadratic'. Returns None when it is undefined (no variation)."""
    labels = labels or sorted(set(a) | set(b))
    k, n = len(labels), len(a)
    if n == 0 or k < 2:
        return None
    idx = {l: i for i, l in enumerate(labels)}
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[idx[x]][idx[y]] += 1
    ra = [sum(r) for r in obs]
    cb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    w = lambda i, j: (0.0 if i == j else 1.0) if weights is None else ((i - j) ** 2) / ((k - 1) ** 2)
    num = sum(w(i, j) * obs[i][j] for i in range(k) for j in range(k))
    den = sum(w(i, j) * ra[i] * cb[j] / n for i in range(k) for j in range(k))
    if den == 0:
        return None  # both raters used one single label: agreement cannot be separated from chance
    return round(1 - num / den, 4)


def band(k):
    if k is None:
        return "undefined (no variation in the labels)"
    return ("poor" if k < 0.2 else "fair" if k < 0.4 else "moderate" if k < 0.6 else "substantial" if k < 0.8 else "almost perfect")


def main(p1=None, p2=None):
    p1 = Path(p1 or RESULTS / "generation_human_review_rater1.csv")
    p2 = Path(p2 or RESULTS / "generation_human_review_rater2.csv")
    r1, r2 = read(p1), read(p2)
    keys = [k for k in r1 if k in r2]
    rel1, rel2, un1, un2, rows = [], [], [], [], []
    for k in keys:
        a, b = _int(r1[k]["human_relevance_1to5"]), _int(r2[k]["human_relevance_1to5"])
        c, d = _int(r1[k]["human_unsupported_count"]), _int(r2[k]["human_unsupported_count"])
        if None in (a, b, c, d):
            continue
        rel1.append(a); rel2.append(b); un1.append(c); un2.append(d); rows.append(k)
    n = len(rows)
    if n == 0:
        sys.exit("No CV has all four ratings from both raters yet. Check that both files are filled and saved as CSV.")
    any1, any2 = [int(x > 0) for x in un1], [int(x > 0) for x in un2]
    out = {"n_cvs_rated_by_both": n, "n_rows_in_files": [len(r1), len(r2)],
           "relevance_1to5": {"exact_agreement": round(sum(a == b for a, b in zip(rel1, rel2)) / n, 4),
                              "within_one_point": round(sum(abs(a - b) <= 1 for a, b in zip(rel1, rel2)) / n, 4),
                              "kappa_quadratic_weighted": cohen_kappa(rel1, rel2, [1, 2, 3, 4, 5], "quadratic"),
                              "mean_rater1": round(sum(rel1) / n, 3), "mean_rater2": round(sum(rel2) / n, 3)},
           "unsupported_statements": {"exact_count_agreement": round(sum(a == b for a, b in zip(un1, un2)) / n, 4),
                                      "any_unsupported_agreement": round(sum(a == b for a, b in zip(any1, any2)) / n, 4),
                                      "kappa_any_unsupported": cohen_kappa(any1, any2, [0, 1]),
                                      "mean_count_rater1": round(sum(un1) / n, 3), "mean_count_rater2": round(sum(un2) / n, 3),
                                      "cvs_with_any_unsupported_rater1": sum(any1), "cvs_with_any_unsupported_rater2": sum(any2)}}
    out["relevance_1to5"]["interpretation"] = band(out["relevance_1to5"]["kappa_quadratic_weighted"])
    out["unsupported_statements"]["interpretation"] = band(out["unsupported_statements"]["kappa_any_unsupported"])
    by_mode = {}
    for (mode, _id), a, b, c, d in zip(rows, rel1, rel2, un1, un2):
        m = by_mode.setdefault(mode, {"n": 0, "rel": 0.0, "unsup": 0.0})
        m["n"] += 1; m["rel"] += (a + b) / 2; m["unsup"] += (c + d) / 2
    out["by_arm_mean_of_two_raters"] = {m: {"n_cvs": v["n"], "relevance_1to5": round(v["rel"] / v["n"], 3),
                                            "unsupported_statements_per_cv": round(v["unsup"] / v["n"], 3)} for m, v in by_mode.items()}
    # disagreements to discuss (and to use as error examples in the report)
    out["largest_disagreements"] = [{"mode": k[0], "id": k[1], "relevance": [a, b], "unsupported": [c, d]}
                                    for k, a, b, c, d in sorted(zip(rows, rel1, rel2, un1, un2), key=lambda t: -(abs(t[1] - t[2]) + abs(t[3] - t[4])))[:5]]
    RESULTS.mkdir(exist_ok=True)
    json.dump(out, open(RESULTS / "human_eval.json", "w"), indent=2)
    print(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    main(*(sys.argv[1:3]))
