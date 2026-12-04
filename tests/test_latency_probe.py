from eval import latency_probe as lp


def test_percentiles_nearest_rank():
    v = list(range(1, 101))
    assert lp.pct(v, 0.5) == 50 and lp.pct(v, 0.95) == 95 and lp.pct([], 0.5) is None
    assert lp.pct([2.0], 0.95) == 2.0


def test_summarise_counts_failures_and_excludes_them_from_latency():
    log = [{"label": "a", "seconds": 1.0, "ok": True, "status": 200}, {"label": "a", "seconds": 9.0, "ok": False, "status": 502},
           {"label": "a", "seconds": 3.0, "ok": True, "status": 200}]
    s = lp.summarise(log)["a"]
    assert s["requests"] == 3 and s["failed"] == 1 and s["max_s"] == 3.0 and s["failure_rate"] == round(1 / 3, 4)
