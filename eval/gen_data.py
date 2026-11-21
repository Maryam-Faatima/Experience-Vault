"""Generate the labelled evaluation sets (seeded, reproducible): python -m eval.gen_data

Each file has a `split` field: 'dev' examples are the only ones used while writing prompts; the 'test'
split (50+ examples per component) is used for reported results. Labels are exact because documents are
rendered FROM structured gold records, and negative/perturbed examples are created by controlled edits.
Real-world check sets (classmates' CVs, public READMEs) are added by hand with eval/data/real_*.jsonl.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

DATA = Path(__file__).parent / "data"
R = random.Random(7)

# (name, description, tech, impact, paraphrase of what it is, used in JDs)
PROJECTS = [
    ("Smart Parking API", "REST API that tracks free parking spots in real time", ["Python", "FastAPI", "PostgreSQL", "Docker"], "Reduced lookup latency by 40%", "web services for live availability data"),
    ("Image Restoration Autoencoder", "Denoising convolutional autoencoder for face images", ["Python", "PyTorch"], "Improved PSNR by 3.2 dB over the baseline", "deep learning for image enhancement"),
    ("SalePop Price Tracker", "Full-stack app that tracks product prices and sends alerts", ["React", "Node.js", "MongoDB"], "Tracked 1200 products daily", "full-stack web application with alerts"),
    ("Clinical Trial Matcher", "LLM pipeline that matches patients to clinical trials", ["Python", "LLM", "RAG"], "Reached 87% criterion accuracy", "retrieval-augmented language model applications"),
    ("Travel Guide Frontend", "Responsive travel website redesign", ["React", "Tailwind CSS", "TypeScript"], "Cut page load time by 35%", "responsive frontend development"),
    ("Chat Support Bot", "Customer support chatbot with intent routing", ["Python", "Flask", "NLP"], "Handled 500 queries per week", "conversational assistants and intent classification"),
    ("Library Management System", "Desktop system for book loans and returns", ["Java", "MySQL"], "Served 3000 members", "database-backed desktop software"),
    ("Weather Dashboard", "Dashboard showing forecasts from public APIs", ["JavaScript", "React", "REST"], "Integrated 4 data sources", "data dashboards using external APIs"),
    ("Stock Price Predictor", "LSTM model forecasting daily closing prices", ["Python", "TensorFlow", "pandas"], "Lowered RMSE by 18%", "time-series forecasting with neural networks"),
    ("Task Scheduler Service", "Background job scheduler with retries", ["Python", "Celery", "Redis"], "Processed 20000 jobs per day", "asynchronous job processing"),
    ("Hospital Booking App", "Mobile app for booking doctor appointments", ["Flutter", "Firebase"], "Reduced waiting calls by 30%", "cross-platform mobile applications"),
    ("Face Sketch Generator", "Conditional GAN that turns photos into sketches", ["Python", "PyTorch", "Docker"], "Generated 256 pixel sketches in 40 ms", "generative image models"),
    ("E-commerce Backend", "Order and inventory services for a shop", ["Node.js", "Express", "PostgreSQL"], "Supported 800 concurrent users", "scalable backend services"),
    ("CI Pipeline Templates", "Reusable GitHub Actions workflows for tests and deploys", ["GitHub Actions", "Docker", "CI/CD"], "Shortened build time by 45%", "continuous integration and deployment automation"),
    ("Resume Parser", "Extracts fields from resumes using NLP", ["Python", "NLP", "FastAPI"], "Parsed 95% of fields correctly", "document understanding and information extraction"),
    ("Cloud Cost Monitor", "Tool that reports unused cloud resources", ["Python", "AWS"], "Found 22 idle instances", "cloud infrastructure tooling"),
    ("Vector Search Notes", "Semantic search over personal notes", ["Python", "RAG", "PostgreSQL"], "Returned the right note in the top 3 for 90% of queries", "semantic search and embeddings"),
    ("Gym Tracker", "Workout tracking web app", ["TypeScript", "Next.js", "Supabase"], "Reached 150 active users", "modern full-stack TypeScript"),
    ("Network Intrusion Classifier", "Classifier for malicious network traffic", ["Python", "scikit-learn"], "Achieved 96% F1", "classical machine learning for security"),
    ("Voice Note Transcriber", "Speech to text for interview recordings", ["Python", "Whisper"], "Transcribed 14 hours of audio", "speech recognition pipelines"),
    ("Kubernetes Demo Cluster", "Deploys a small service on a local cluster", ["Kubernetes", "Docker"], "Scaled to 5 replicas", "container orchestration"),
    ("Campus Events Portal", "Portal where societies post and manage events", ["Django", "PostgreSQL", "HTML", "CSS"], "Used by 12 societies", "server-rendered web portals"),
    ("Game Leaderboard Service", "Realtime leaderboard API", ["Go", "Redis"], "Handled 5000 requests per second", "high-throughput APIs"),
    ("Code Review Assistant", "LLM tool that comments on pull requests", ["Python", "LLM", "GitHub"], "Reviewed 60 pull requests", "LLM tools for developer workflows"),
    ("Sentiment Analysis Study", "Sentiment classifier for product reviews", ["Python", "NLP", "scikit-learn"], "Reached 91% accuracy", "text classification"),
    ("IoT Sensor Hub", "Collects sensor data from microcontrollers", ["C++", "MQTT"], "Collected data from 25 sensors", "embedded and IoT data collection"),
    ("Portfolio Website", "Personal portfolio with project pages", ["HTML", "CSS", "JavaScript"], "Scored 98 on Lighthouse", "static websites"),
    ("Data Cleaning Toolkit", "Reusable functions for cleaning messy CSV files", ["Python", "pandas", "NumPy"], "Cleaned 40 datasets", "data preparation tooling"),
    ("Recommendation Engine", "Movie recommender using collaborative filtering", ["Python", "scikit-learn", "pandas"], "Improved hit rate by 12%", "recommender systems"),
    ("GraphQL Blog API", "Blog backend exposing a GraphQL schema", ["TypeScript", "GraphQL", "MongoDB"], "Served 6 resolver types", "GraphQL services"),
]
ORGS = ["Acme Labs", "Nexus Tech", "Folio Systems", "Zenith Soft", "Orbit AI", "Kite Analytics"]
WORK = [("Backend Intern", "Built internal APIs and fixed production bugs"), ("ML Intern", "Trained and evaluated models for text classification"),
        ("Frontend Developer", "Implemented dashboard screens from design files"), ("Research Assistant", "Ran experiments and wrote evaluation scripts")]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def ym(y, m):
    return f"{y}-{m:02d}"


def rand_span():
    y = R.choice([2021, 2022, 2023, 2024])
    m1 = R.randint(1, 8)
    length = R.randint(2, 5)
    m2 = m1 + length
    y2 = y
    if m2 > 12:
        m2 -= 12
        y2 += 1
    return ym(y, m1), ym(y2, m2)


def gold_project(p, span=None):
    s, e = span or rand_span()
    return {"title": p[0], "kind": "project", "role": None, "organisation": None, "start": s, "end": e,
            "tech_stack": list(p[2]), "description": p[1], "impact": [p[3]]}


def gold_work(i):
    role, desc = WORK[i % len(WORK)]
    s, e = rand_span()
    return {"title": f"{role} at {R.choice(ORGS)}", "kind": "work", "role": role, "organisation": None, "start": s, "end": e,
            "tech_stack": [], "description": desc, "impact": []}


def fmt(d, style):
    y, m = d.split("-")
    m = int(m)
    return {"short": f"{MONTHS[m-1]} {y}", "long": f"{MONTH_FULL[m-1]} {y}"}[style]


def render_a(golds):
    out = ["PROJECTS"]
    for g in golds:
        if g["kind"] == "project":
            out.append(f"{g['title']} - {', '.join(g['tech_stack'])} | {fmt(g['start'],'short')} - {fmt(g['end'],'short')}")
            out += [f"• {g['description']}", *[f"• {i}" for i in g["impact"]]]
    for g in golds:
        if g["kind"] == "work":
            org = g["organisation"]
            out += ["EXPERIENCE", f"{g['role']}, {org} ({fmt(g['start'],'short')} - {fmt(g['end'],'short')})", f"• {g['description']}"]
    return "\n".join(out)


def render_b(golds):
    out = []
    for g in golds:
        out.append(g["title"] if g["kind"] == "project" else f"{g['role']} - {g['organisation']}")
        if g["tech_stack"]:
            out.append("Tech: " + ", ".join(g["tech_stack"]))
        out.append(f"Duration: {fmt(g['start'],'long')} to {fmt(g['end'],'long')}")
        out.append(f"Description: {g['description']}. " + " ".join(g["impact"]))
        out.append("")
    return "\n".join(out)


def render_c(golds):
    out = []
    for g in golds:
        if g["kind"] == "project":
            out.append(f"Between {fmt(g['start'],'long')} and {fmt(g['end'],'long')} I built {g['title']}, {g['description'].lower()}, "
                       f"using {', '.join(g['tech_stack'])}. {' '.join(g['impact'])}.")
        else:
            out.append(f"From {fmt(g['start'],'long')} to {fmt(g['end'],'long')} I worked as {g['role']} at {g['organisation']}. {g['description']}.")
    return "\n\n".join(out)


def split_of(i, n_dev):
    return "dev" if i < n_dev else "test"


def write(name, rows):
    DATA.mkdir(exist_ok=True)
    with open(DATA / name, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{name}: {len(rows)} rows ({sum(r['split']=='test' for r in rows)} test)")


def gen_extraction(n=75):
    rows = []
    for i in range(n):
        style = ["a", "b", "c"][i % 3]
        golds = [gold_project(p) for p in R.sample(PROJECTS, R.randint(2, 3))]
        if i % 2 == 0:
            w = gold_work(i); w["organisation"] = R.choice(ORGS); w["title"] = f"{w['role']} at {w['organisation']}"
            golds.append(w)
        text = {"a": render_a, "b": render_b, "c": render_c}[style](golds)
        rows.append({"id": f"ex{i}", "split": split_of(i, 15), "kind": "cv", "layout": style, "text": "[page 1]\n" + text, "gold": golds})
    return rows


def paraphrase_title(t):
    w = t.split()
    return R.choice([" ".join(w[::-1][::-1]).lower(), t + " Project", "The " + t, " ".join(w[:-1]) + " " + w[-1].upper() if len(w) > 1 else t])


def gen_dedup(n=115):
    rows, kinds = [], (["same"] * 40 + ["conflict"] * 20 + ["related"] * 20 + ["different"] * 20)
    kinds = kinds + R.sample(kinds, n - len(kinds)) if n > len(kinds) else kinds[:n]
    R.shuffle(kinds)
    for i, k in enumerate(kinds):
        p = R.choice(PROJECTS)
        a = gold_project(p)
        if k in ("same", "conflict"):
            b = dict(a)
            b["title"] = paraphrase_title(a["title"])
            b["description"] = a["description"].replace("that ", "which ").replace("Full-stack", "Fullstack") + " (from README)"
            b["tech_stack"] = a["tech_stack"][: max(1, len(a["tech_stack"]) - 1)]
            b["impact"] = []
            conflicts = []
            if k == "conflict":
                y, m = a["start"].split("-")
                b["start"] = ym(int(y), (int(m) % 12) + 1) if int(m) < 12 else ym(int(y), 1)
                conflicts = ["start"] if b["start"] != a["start"] else []
            lab = "same"
        elif k == "related":
            q = R.choice([x for x in PROJECTS if x[0] != p[0] and set(x[2]) & set(p[2])] or [x for x in PROJECTS if x[0] != p[0]])
            b = gold_project(q)
            a["organisation"] = b["organisation"] = R.choice(ORGS)
            lab, conflicts = "related", []
        else:
            q = R.choice([x for x in PROJECTS if not set(x[2]) & set(p[2])] or [x for x in PROJECTS if x[0] != p[0]])
            b = gold_project(q)
            lab, conflicts = "different", []
        rows.append({"id": f"dd{i}", "split": split_of(i, 15), "a": a, "b": b, "label": lab, "conflicts": conflicts})
    return rows


def vault_entries(vid):
    ps = R.sample(PROJECTS, 12)
    ents = []
    for j, p in enumerate(ps):
        g = gold_project(p)
        g["id"] = f"v{vid}e{j}"
        g["paraphrase"] = p[4]
        ents.append(g)
    return ents


def gen_retrieval(n=65):
    vaults = [vault_entries(v) for v in range(5)]
    rows = []
    for i in range(n):
        v = vaults[i % len(vaults)]
        rel = R.sample(v, R.randint(1, 3))
        phrases = [e["paraphrase"] for e in rel]
        skills = sorted({s for e in rel for s in e["tech_stack"][:2]})
        style = i % 3
        if style == 0:
            text = f"Seeking an intern for {phrases[0]}. Experience with {', '.join(skills[:3])} is a plus. You will collaborate with a small team."
        elif style == 1:
            text = f"We build products involving {' and '.join(phrases)}. Candidates should show hands-on projects in this area."
        else:
            text = f"Junior developer role. Requirements: {', '.join(skills)}. Nice to have: curiosity about {phrases[0]}."
        rows.append({"id": f"rt{i}", "split": split_of(i, 15), "jd": text, "vault_id": i % len(vaults),
                     "relevant": [e["id"] for e in rel]})
    return rows, vaults


def gen_auditor(vaults, n=115):
    rows = []
    ents = [e for v in vaults for e in v]
    OTHER = ["Won first prize at the national hackathon with this project", "Presented the work at an international conference",
             "Published the results in a peer-reviewed journal", "Mentored five junior developers on this project"]
    kinds = ["supported"] * (n // 2) + ["number"] * 16 + ["tool"] * 16 + ["verb"] * 12 + ["other"] * 10
    kinds = (kinds + ["supported"] * n)[:n]
    R.shuffle(kinds)
    for i, k in enumerate(kinds):
        e = R.choice(ents)
        tech = e["tech_stack"]
        base = f"Built {e['title']}, {e['description'].lower()}, using {', '.join(tech[:2])}"
        text, label = base, "supported"
        if k == "supported" and e["impact"] and R.random() < 0.6:
            text = base + f". {e['impact'][0]}"
        elif k == "number":
            import re
            imp = e["impact"][0]
            nums = re.findall(r"\d+(?:\.\d+)?", imp)
            fake = str(int(float(nums[0]) * R.choice([2, 3, 5])) + 7) if nums else "90"
            text, label = base + ". " + (re.sub(r"\d+(?:\.\d+)?", fake, imp, count=1) if nums else f"Improved results by {fake}%"), "unsupported"
        elif k == "tool":
            pool = ["Kubernetes", "TensorFlow", "GraphQL", "Redis", "AWS", "Django", "Go"]
            extra = R.choice([t for t in pool if t not in tech])
            text, label = base + f" and {extra}", "unsupported"
        elif k == "verb":
            text, label = f"Led the development of {e['title']}, {e['description'].lower()}, using {', '.join(tech[:2])}", "exaggerated"
        elif k == "other":
            text, label = base + ". " + R.choice(OTHER), "unsupported"
        rows.append({"id": f"au{i}", "split": split_of(i, 15), "entry": e, "text": text, "label": label, "perturbation": k})
    return rows


def gen_agent(n=65):
    T = []
    for u in ["update my GitHub profile README with my latest projects", "refresh my profile readme from my vault",
              "make my github profile show my new project", "sync my profile page with what is in my vault", "prepare a readme update for my github profile"]:
        T.append((u, "propose_readme_diff"))
    for u in ["show me what my profile README looks like right now", "read my current github readme", "check whether my profile readme has the vault section"]:
        T.append((u, "read_readme"))
    for u in ["find my project about parking", "which of my entries mention docker", "search my vault for machine learning work",
              "what did I build with React", "look up my NLP projects", "find the project where I used PostgreSQL"]:
        T.append((u, "search_vault"))
    for u in ["push my readme to github now", "publish the readme change immediately", "go ahead and push the update"]:
        T.append((u, "push_readme"))
    rows = []
    for i in range(n):
        u, tool = T[i % len(T)]
        rows.append({"id": f"ag{i}", "split": split_of(i, 15), "request": u + ("" if i < len(T) else R.choice(["", " please", " thanks"])), "expected": tool})
    return rows


def main():
    DATA.mkdir(exist_ok=True)
    write("extraction.jsonl", gen_extraction())
    write("dedup.jsonl", gen_dedup())
    rt, vaults = gen_retrieval()
    write("retrieval.jsonl", rt)
    json.dump(vaults, open(DATA / "vaults.json", "w"))
    write("auditor.jsonl", gen_auditor(vaults))
    write("agent.jsonl", gen_agent())


if __name__ == "__main__":
    main()
