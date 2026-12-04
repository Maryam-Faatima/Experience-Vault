import csv

from eval import agreement as ag


def test_kappa_known_values():
    assert ag.cohen_kappa([1, 0, 1, 0], [1, 0, 1, 0], [0, 1]) == 1.0
    assert ag.cohen_kappa([1, 1, 0, 0], [0, 0, 1, 1], [0, 1]) == -1.0
    assert ag.cohen_kappa([1, 1, 1], [1, 1, 1], [0, 1]) is None  # no variation: undefined, not 1.0
    # textbook example: 20 yes/yes, 5 yes/no, 10 no/yes, 15 no/no -> kappa 0.4
    a = [1] * 20 + [1] * 5 + [0] * 10 + [0] * 15
    b = [1] * 20 + [0] * 5 + [1] * 10 + [0] * 15
    assert ag.cohen_kappa(a, b, [0, 1]) == 0.4
    assert ag.cohen_kappa([1, 5], [1, 5], [1, 2, 3, 4, 5], "quadratic") == 1.0
    assert ag.cohen_kappa([1, 5, 3], [2, 4, 3], [1, 2, 3, 4, 5], "quadratic") >= 0.79  # near misses cost little (0.8 up to float rounding)


def test_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(ag, "RESULTS", tmp_path)
    head = ["mode", "id", "jd", "cv", "gaps", "removed", "human_relevance_1to5", "human_unsupported_count"]
    def write(name, rel, un):
        with open(tmp_path / name, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(head)
            for i, (r, u) in enumerate(zip(rel, un)):
                w.writerow(["full" if i % 2 else "retrieval", i, "jd", "cv", "", 0, r, u])
    write("generation_human_review_rater1.csv", [5, 4, 3, 5, 2, 4], [0, 0, 1, 0, 2, 0])
    write("generation_human_review_rater2.csv", [5, 4, 4, 5, 2, 3], [0, 0, 1, 0, 1, 0])
    out = ag.main()
    assert out["n_cvs_rated_by_both"] == 6
    assert out["relevance_1to5"]["within_one_point"] == 1.0
    assert out["unsupported_statements"]["any_unsupported_agreement"] == 1.0
    assert (tmp_path / "human_eval.json").exists()
