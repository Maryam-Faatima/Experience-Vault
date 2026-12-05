# Experience Vault (AI-4009 Generative AI, Section B)

Track: Pure Product. Team: Eman Ul Huda (23i-2559), Maryam Fatima (23i-0788), Iman Suleiman (23i-0618). Supervisor: Dr. Akhtar Jamil.

Experience Vault imports a developer's CV, GitHub repositories and certificates into one verified vault, builds
job-tailored CVs whose every claim is traceable to evidence, answers questions about the vault with a grounded
assistant, syncs a GitHub profile README behind an approval gate, prepares LinkedIn and Rozee.pk text, drafts dev.to articles
and warns when a CV is out of date. Nothing is written anywhere without the user's approval.

## Live demo
| Part | URL |
|---|---|
| Web app (Vercel) | https://experience-vault-seven.vercel.app/ |
| API (Render) | https://experience-vault.onrender.com (health check: `/health`, interactive docs: `/docs`) |

The API runs on Render's free plan, so the first request after a quiet period takes 30 to 60 seconds while it wakes up.
The hosted demo uses the hashing embedder to fit the free 512 MB instance; reported evaluation results use BGE (`EMBEDDER=bge`) locally.
Database: Supabase Postgres. Deployment notes: `DEPLOY.md`.

## Architecture
```
React app (frontend/)  --HTTPS + JWT-->  FastAPI (app/api.py)
                                          |- auth.py           signup, login, JWT
                                          |- ingest/           parse, extract, GitHub import
                                          |- vault/            staging, dedup, conflicts, merge
                                          |- tailor/           JD parse, hybrid retrieval, writer, auditor
                                          |- agent/assistant   RAG + tool-calling assistant
                                          |- sync/             README diff, approval, push; LinkedIn/Rozee text; dev.to draft
                                          |- vault/stale.py    CV freshness check
                                          |- llm/router        every model call (see below)
                                          '- SQLite / Postgres via SQLAlchemy
```

| Feature | Where |
|---|---|
| F1 Import and extraction (CV PDF/DOCX/text, GitHub repos) | `app/ingest/` |
| F2 Vault, duplicate and conflict handling | `app/vault/` |
| F3 Evidence-verified skills: each skill marked verified, self-stated or unsupported (`GET /skills/verified`) | `app/vault/skill_proof.py` |
| F4 Hybrid retrieval and job-specific CV | `app/tailor/` |
| F5 Groundedness auditor (rules + LLM judge, max 2 revisions) | `app/tailor/auditor.py` |
| F6 GitHub README sync with human approval, typed tool agent | `app/sync/` |
| Vault assistant: retrieval-augmented answers with tool calling and checked citations | `app/agent/assistant.py` |
| Other platforms: LinkedIn and Rozee.pk suggested text (copy-paste, never written), dev.to private draft behind approval | `app/sync/platforms.py`, `app/sync/devto.py` |
| F7 Profile drift report: CV vs GitHub, score plus specific findings (`GET /drift`) | `app/vault/drift.py` |
| Stale-CV warning: confirmed entries newer than a generated CV and relevant to its job | `app/vault/stale.py` |
| Accounts: email and password, JWT sessions | `app/auth.py` |
| AI observability: every call logged with prompt version, latency, tokens, cost, fallback; `GET /observability` gives p50/p95 per prompt version | `app/llm/router.py`, `app/api.py` |
| Model router with API budget protection | `app/llm/` |

### How API usage is kept low
Every model call goes through `app/llm/router.py`, cheapest step first:
1. **Skip work already done.** Re-importing the same file, or a repository whose README has not changed, costs no call. Repositories without a README are built from GitHub's own data with no model call.
2. **Response cache.** An identical request (same task, schema and prompt) is answered from the database.
3. **Daily budget per user** (`DAILY_LLM_CALLS_PER_USER`). Cache hits do not count.
4. **Local rate limiter** (`RPM_GROQ`, `RPM_GEMINI`) waits a few seconds instead of triggering a 429.
5. **Retry once** on temporary failures (429 with a short Retry-After, 5xx, timeout).
6. **Circuit breaker.** After a bad key, missing model, exhausted quota or rate limit, the provider is skipped for a cooldown, so requests go straight to the fallback instead of failing twice.
7. **Retrieval first.** The assistant and the CV writer only send the most relevant entries, not the whole vault.

### Error handling
All errors return `{"error": {"code", "message", "hint", "source", "retry_after", "details"}}`. Provider failures are
classified (bad key, model not found, rate limited, quota exhausted, DNS failure, connection refused, timeout, TLS),
and when every provider fails the error lists each one's reason. `GET /health/providers` checks keys and model
names without generating text. The React client separately detects "API not running", "API blocking this page
(CORS)", "offline", "HTTPS page calling HTTP API" and timeouts.

## Run locally
Backend (from the project folder):
```
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp; then add GROQ_API_KEY and/or GEMINI_API_KEY
uvicorn app.api:app --port 8000
```
The API reads `.env` itself; no export step is needed. Restart it after editing `.env`.

Frontend (second terminal):
```
cd frontend
npm install
npm run dev                       # http://localhost:5173
```
Create an account on the sign-up page. API docs: http://localhost:8000/docs

## Run with Docker
```
cp .env.example .env              # add your keys
docker compose up --build         # web http://localhost:8080 , API http://localhost:8000/docs
```

## Documentation
| Document | Content |
|---|---|
| `docs/PRD.md` | Requirements and acceptance criteria |
| `docs/ARCHITECTURE.md` | Components, data model, AI vs deterministic parts, safety |
| `docs/AI_CARD.md` | One card per AI component: purpose, model, data, metrics, limits |
| `docs/openapi.json` | API specification (also live at `/docs`) |
| `docs/USER_GUIDE_AND_RUNBOOK.md` | How to use the product; how to deploy and operate it |
| `docs/AI_TOOL_DECLARATION.md` | Use of AI tools in building this project |

## Tests and evaluation
```
python -m pytest -q tests                       # functional tests (mock LLM, no network)
python -m eval.gen_data                         # regenerate labelled sets (seeded)
python -m eval.run all --baselines-only         # harness check, no LLM calls
python -m eval.run all                          # real run: needs keys and EMBEDDER=bge
python -m eval.robustness                       # robustness/injection guards, offline, no keys
python -m eval.robustness --live                # same attacks against the real model (about 18 calls)
pip install python-pptx
python -m eval.make_slides --tests "52 passed"   # builds eval/results/evaluation_results.pptx from the results
```
Set `LLM_CACHE=0` for evaluation runs so every measured call reaches the model. On free-tier quotas set `EVAL_RESUME=1`:
answers already obtained are reused and only the missing items are called, and a run reports its `llm_failure_rate` so
a half-finished run cannot be mistaken for a result. `EVAL_GEN_N=25` limits the generation comparison to the first 25 queries.
Several keys per provider can be given comma separated; the next key is used when one is rejected or out of quota.

### Results (test split, BGE embeddings, Groq `openai/gpt-oss-120b`)
| Component | Baseline | Result |
|---|---|---|
| Extraction (60 docs) | regex: field accuracy 0.4045, F1 0.6279 | LLM: field accuracy 0.9971, F1 1.0 |
| Retrieval (hybrid vs single) | BM25 R@5 0.89, dense 0.88 | hybrid R@5 0.9133, nDCG 0.882, MRR 0.94 |
| Duplicate detection | fuzzy F1 0.60 | embeddings F1 0.8611; embeddings + LLM judge F1 0.7341 |
| Groundedness auditor (100 bullets) | rules F1 0.8989, 3-class 0.91 | LLM only F1 0.9897, 3-class 0.79; **rules + LLM F1 1.0, 3-class 0.97** |
| Tool planner (50 requests) | keyword router 0.82 | LLM planner 0.98 tool selection, 0.94 call success, 0 pushes without approval |

The labelled sets are synthetic and seeded, so extraction and auditor results are close to ceiling; see `docs/AI_CARD.md`
for limits and error analysis. Robustness: all fabricated-claim, injection and noisy-input guards hold offline (`eval/results/robustness.json`);
the live attack results are in `eval/results/robustness_live.json`.

## Safety
Contacts (email, phone) are removed before text is sent to a model. Passwords are hashed (PBKDF2-SHA256).
GitHub tokens are encrypted at rest. No external write happens without an approved diff; neither the planner
nor the assistant can execute the push tool. `DELETE /me` removes all of a user's data (vault, generated documents, drafts, usage and audit rows).
