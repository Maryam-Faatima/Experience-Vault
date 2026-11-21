# Experience Vault (AI-4009 Generative AI, Section B, Assignment 3)

Track: Pure Product. Team: Eman Ul Huda (23i-2559), Maryam Fatima (23i-0788), Iman Suleiman (23i-0618). Supervisor: Dr. Akhtar Jamil.

Experience Vault imports a developer's CV, GitHub repositories and certificates into one verified vault, builds
job-tailored CVs whose every claim is traceable to evidence, and syncs a GitHub profile README behind an approval gate.

## What is implemented in Assignment 3
| Feature | Where |
|---|---|
| F1 Import and extraction (CV PDF/DOCX/text, GitHub repos) | `app/ingest/` |
| F2 Vault, duplicate and conflict handling | `app/vault/` |
| F4 Hybrid retrieval and job-specific CV | `app/tailor/` |
| F5 Groundedness auditor (rules + LLM judge, max 2 revisions) | `app/tailor/auditor.py` |
| F6 GitHub README sync with human approval, typed tool agent | `app/sync/` |
| Model router (Gemini, Groq, Ollama, mock), usage log (latency, tokens, cost) | `app/llm/` |

Planned for Assignment 4: staleness detector, skill verification, drift report, LinkedIn/Rozee.pk suggestions,
Supabase auth, pgvector, CI/CD. Auth here is an `X-User-Id` header only.

## Run with Docker
```
cp .env.example .env        # add GEMINI_API_KEY and/or GROQ_API_KEY
docker compose up --build   # API http://localhost:8000/docs , UI http://localhost:8501
# real BGE embeddings: WITH_BGE=1 docker compose up --build
```

## Run locally
```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt sentence-transformers
cp .env.example .env && export $(grep -v '^#' .env | xargs)
uvicorn app.api:app --port 8000        # terminal 1
streamlit run ui/streamlit_app.py      # terminal 2
```

## Tests and evaluation
```
python -m pytest -q tests                       # functional tests (mock LLM, no network)
python -m eval.gen_data                         # regenerate labelled sets (seeded)
python -m eval.run all --baselines-only         # harness check, no LLM calls
python -m eval.run all                          # real run: needs keys and EMBEDDER=bge
```
Results are written to `eval/results/*.json` (metrics, latency, cost, failure examples) and
`generation_human_review.csv` (fill the two human columns for a 20-CV sample).

Datasets (`eval/data/`, test split only is reported): extraction 60 documents, duplicate/conflict 100 pairs,
retrieval 50 queries, auditor 100 bullets, agent tool use 50 requests. Gold labels come from structured records
that the documents are rendered from. Add hand-labelled real CVs/READMEs as `eval/data/real_*.jsonl`.

## Safety
Contacts (email, phone) are removed before text is sent to a model. GitHub tokens are encrypted at rest.
No external write happens without an approved diff; the planner cannot execute the high-risk `push_readme` tool.
`DELETE /me` removes all of a user's data.
