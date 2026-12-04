"""Latency, cost and failure rate measured on the RUNNING system (Assignment 4: p50/p95, cost, fallback rate).

It creates a throw-away account on the API, imports a few small texts, makes CVs, asks the assistant, runs the tool planner and
LinkedIn text, times each request from the client side, reads the server's own log (/observability, /usage), and deletes the account.
Cost: about 8 live model calls per round (default 8 rounds = about 65 calls, inside the per-user daily budget of 150).

    python -m eval.latency_probe                                   # the deployed API (wakes it first)
    python -m eval.latency_probe http://localhost:8000 --rounds 4  # a local API
Result: eval/results/latency_probe.json
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

DEFAULT_API = "https://experience-vault.onrender.com"
RESULTS = Path(__file__).parent / "results"

PROJECTS = [
    "Smart Parking API. Backend developer, Mar 2023 to Aug 2023. Built a REST API with Python, FastAPI and PostgreSQL for parking slot availability. Reduced lookup time by 40%.",
    "Campus Chatbot. Team member, Jan 2024 to Apr 2024. RAG chatbot over the university handbook using LangChain and Streamlit. Answered 200 student queries in testing.",
    "Web Intern at Nexa. Intern, Jun 2022 to Aug 2022. Built 5 responsive landing pages with React, JavaScript and CSS for clients.",
    "Task Manager App. Solo developer, Sep 2021 to Jan 2022. Mobile to-do app with offline sync built with Flutter and Firebase.",
    "Sentiment Classifier. Researcher, Oct 2023 to Jan 2024. Fine-tuned BERT for tweets with PyTorch and NumPy. Reached 91% accuracy on the test split.",
    "Price Tracker. Developer, Feb 2024 to May 2024. Full-stack price tracking app with React, Node.js and MongoDB. Daily alerts for 1,200 products.",
    "Weather Dashboard. Developer, May 2022 to Oct 2022. JavaScript and React dashboard using REST APIs from four public data sources.",
    "Resume Parser. Developer, Mar 2024 to May 2024. FastAPI service in Python that extracts fields from resumes. Parsed 95% of fields correctly.",
]
JDS = [
    "Backend intern. Python, FastAPI, PostgreSQL, Docker. REST APIs, unit tests.",
    "Machine learning intern. Python, PyTorch, NumPy. Fine-tuning and evaluation of language models.",
    "Frontend developer. React, JavaScript, CSS. Responsive design, REST integration.",
    "Full-stack developer. React, Node.js, MongoDB, Docker. Kubernetes is a plus.",
]
QUESTIONS = ["Which of my projects use Python?", "What did I build with React?", "Which project had the best measurable result?", "Which projects used a database?"]
PLANS = ["Search my vault for Python projects", "Find my entries about React", "Search the vault for machine learning work", "Look up my database projects"]


def pct(vals, q):
    if not vals:
        return None
    v = sorted(vals)
    return round(v[min(len(v) - 1, max(0, int(-(-q * len(v) // 1)) - 1))], 3)  # nearest rank


class Client:
    def __init__(self, base):
        self.base, self.token, self.log = base.rstrip("/"), None, []

    def call(self, method, path, body=None, label=None, timeout=120):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        t0, status, out = time.time(), 0, None
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status, out = r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            status = e.code
            try:
                out = json.loads(e.read())
            except Exception:  # noqa: BLE001
                out = None
        except Exception as e:  # noqa: BLE001  (timeout, DNS, connection)
            out = {"error": {"code": type(e).__name__, "message": str(e)[:120]}}
        dt = time.time() - t0
        if label:
            self.log.append({"label": label, "seconds": dt, "ok": 200 <= status < 300, "status": status})
        return status, out


def summarise(log):
    by = {}
    for r in log:
        by.setdefault(r["label"], []).append(r)
    res = {}
    for k, rs in by.items():
        ok = [r["seconds"] for r in rs if r["ok"]]
        res[k] = {"requests": len(rs), "failed": sum(not r["ok"] for r in rs), "failure_rate": round(sum(not r["ok"] for r in rs) / len(rs), 4),
                  "p50_s": pct(ok, 0.5), "p95_s": pct(ok, 0.95), "max_s": round(max(ok), 3) if ok else None}
    return res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = args[0] if args else DEFAULT_API
    rounds = int(sys.argv[sys.argv.index("--rounds") + 1]) if "--rounds" in sys.argv else 8
    c = Client(base)
    print(f"API {base}: waking it up (first call can take up to 90 s)...")
    for _ in range(12):
        s, _o = c.call("GET", "/health", timeout=30)
        if s == 200:
            break
        time.sleep(8)
    else:
        sys.exit("The API did not answer /health. Check the URL or try again in a minute.")
    email = f"probe-{uuid.uuid4().hex[:10]}@example.com"
    s, o = c.call("POST", "/auth/signup", {"email": email, "password": "probe-" + uuid.uuid4().hex[:12], "name": "Latency Probe"}, "signup")
    if s != 200:
        sys.exit(f"Could not create the probe account: {o}")
    c.token = o["token"]
    c.call("GET", "/health/providers", label="health_providers")
    try:
        for i in range(rounds):
            s, o = c.call("POST", "/import/text", {"name": f"probe {i}", "text": PROJECTS[i % len(PROJECTS)] + f" (probe {i})", "kind": "text"}, "import_text")
            print(f"round {i + 1}/{rounds}: import {s}", end="", flush=True)
            if i == rounds - 1 or i == 0:
                pass
        s, ents = c.call("GET", "/entries?status=pending")
        for e in (ents or []) if isinstance(ents, list) else []:
            c.call("POST", f"/entries/{e['id']}/confirm", label="confirm_entry")
        print()
        for i in range(rounds):
            c.call("POST", "/cv/generate", {"job_description": JDS[i % len(JDS)], "mode": "full", "name": "Latency Probe"}, "cv_generate_full")
            c.call("POST", "/assistant/chat", {"message": QUESTIONS[i % len(QUESTIONS)], "history": []}, "assistant_chat")
            c.call("POST", "/agent", {"request": PLANS[i % len(PLANS)]}, "agent_planner")
            if i % 2 == 0:
                c.call("POST", "/platforms/linkedin/suggest", {"current_text": ""}, "linkedin_text")
            c.call("GET", "/stale", label="stale_check")
            print(f"round {i + 1}/{rounds} done", flush=True)
        _s, obs = c.call("GET", "/observability?limit=2000")
        _s, usage = c.call("GET", "/usage")
    finally:
        c.call("DELETE", "/me")
    client = summarise(c.log)
    out = {"api": base, "rounds": rounds, "client_side": client, "server_side_observability": obs, "server_usage": usage,
           "note": "Client times include the network. Server p50/p95 cover live model calls only (cache hits excluded)."}
    RESULTS.mkdir(exist_ok=True)
    json.dump(out, open(RESULTS / "latency_probe.json", "w"), indent=2)
    print("\n== client-side (what a user feels)")
    for k, v in client.items():
        print(f"{k:20s} n={v['requests']:3d} p50={v['p50_s']} p95={v['p95_s']} failed={v['failed']}")
    if isinstance(obs, dict) and obs.get("overall"):
        o = obs["overall"]
        print(f"\n== server-side model calls: {o['calls']} calls, p50 {o['p50_latency_s']} s, p95 {o['p95_latency_s']} s, "
              f"failure rate {o['failure_rate']}, fallback rate {o['fallback_rate']}, cost ${o['cost_usd']}")
    print("\nSaved eval/results/latency_probe.json")


if __name__ == "__main__":
    main()
