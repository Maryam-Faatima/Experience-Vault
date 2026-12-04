# Experience Vault: AI Card

One card per AI component. Models are configurable through environment variables; the values below are the defaults in
`.env.example` and the ones used for the reported results. The only open cell is **PENDING** (CV generation, final run): fill it
from `eval/results/generation.json` and `human_eval.json` once those runs finish.

## Models used

| Model | Version / id | Where | Role |
|---|---|---|---|
| Groq `openai/gpt-oss-120b` | `GROQ_MODEL` | `app/llm/providers.py` | primary text model for every LLM task |
| Google `gemini-3.8-flash` | `GEMINI_MODEL` | `app/llm/providers.py` | fallback when the primary is rate limited, out of quota or down |
| `BAAI/bge-small-en-v1.5` | `BGE_MODEL` | `app/embeddings.py` | dense embeddings for retrieval and duplicate detection (the hosted free-tier demo uses a hashing embedder to fit 512 MB) |
| BM25 (`rank_bm25`) | library | `app/tailor/retrieval.py` | lexical retrieval (not a neural model) |

All text-model outputs are requested as JSON and validated against a Pydantic schema (`app/schemas.py`) before code uses them. One
retry with the validation error is allowed; after that the call fails and the fallback provider is tried.

## 1. Entry extraction (`app/ingest/extract.py`)

| | |
|---|---|
| Purpose | Turn a CV, README or certificate text into structured vault entries (title, kind, role, organisation, dates, tech stack, impact, source quote). |
| Models | Primary and fallback text models above. Baseline: regex parser. |
| Data | The user's own uploaded text, after email and phone numbers are removed. Evaluation: 60 synthetic CVs in three layouts (`eval/data/extraction.jsonl`, 75 labelled documents in total, held-out test split). |
| Results | Regex baseline: field accuracy 0.4045, entry recall 0.4576, F1 0.6279. **LLM (all 60 documents, 0% failures): field accuracy 0.9971, entry precision 1.0, recall 1.0, F1 1.0**; per field: role 0.9333, technologies 0.999, all others 1.0. Three errors in total (two roles inside the title not copied into `role`, one extra technology). The labelled set is synthetic with a few layouts, so this is near ceiling and should not be read as accuracy on arbitrary CVs. |
| Limitations | Long CVs are cut at 24,000 characters. Dates must be YYYY or YYYY-MM after normalisation. Non-English CVs are untested. |
| Risks | Invented dates, numbers or technologies. Instructions hidden in the document. |
| Safeguards | Prompt says to use only text present and to treat the document as data. Output schema validation. Numbers in `impact` must appear in the source. Every entry is staged and needs user confirmation before it enters the vault. Each entry keeps a source quote (`span`). |

## 2. Duplicate and conflict detection (`app/vault/dedup.py`)

| | |
|---|---|
| Purpose | Decide whether a new record is the same as, related to, or different from an existing one, and name conflicting fields. |
| Models | Deterministic keys, BGE embeddings, and the text model as a judge for borderline pairs only. |
| Data | 100 labelled record pairs (same / related / different) with gold conflict fields. |
| Results | String matching only: accuracy 0.79, macro-F1 0.6033. Embeddings only: accuracy 0.92, macro-F1 0.8611. Keys + embeddings + LLM judge: accuracy 0.86, macro-F1 0.7341 (14 judge calls, 0 failures, p50 1.69 s, p95 2.33 s, $0.00002 per request). All three methods have precision and recall of 1.0 on the "same" class. The judge made the overall result worse than embeddings alone, mostly by labelling "related" pairs as "different". |
| Limitations | The "related" class is the hardest; short titles with no description give little signal. |
| Risks | Wrongly merging two different records. |
| Safeguards | Nothing is merged automatically: matches are shown to the user. Conflicting fields are listed side by side. Decision on the final configuration: see the evaluation report. |

## 3. Job description parsing (`app/tailor/jd.py`)

| | |
|---|---|
| Purpose | List a job's requirements with skills and priority (must / nice). |
| Models | Text model. Baseline: lexicon match of every known skill. |
| Data | Job description pasted by the user (first 12,000 characters). |
| Results | No dedicated evaluation. It is measured indirectly through retrieval and CV generation results. **Gap to state in the paper.** |
| Limitations | Skills outside the lexicon in `app/skills.py` are only found by the model. |
| Risks | A missed or invented requirement changes which entries are selected. |
| Safeguards | Code adds lexicon skills the model missed and normalises names. |

## 4. Hybrid retrieval and ranking (`app/tailor/retrieval.py`, `rank.py`)

| | |
|---|---|
| Purpose | Select the vault entries most relevant to a job (CV) or a question (assistant). |
| Models | BM25 and BGE dense embeddings, fused with reciprocal rank fusion (k=60). Ranking weights are fixed in code. |
| Data | 50 job-description queries over 5 synthetic vaults with labelled relevant entries (65 in the full file). |
| Results (embedder `bge`) | BM25: recall@5 0.89, nDCG@5 0.8019, MRR 0.8333. Dense: 0.8833, 0.8529, 0.9367. **Hybrid: 0.9133, 0.882, 0.94.** Hybrid is used in the product. |
| Limitations | Small synthetic vaults (about 12 entries each). Real vaults may be larger and noisier. |
| Risks | A relevant entry is missed and the CV is weaker. |
| Safeguards | The CV page shows which entries were selected and which job skills have no evidence ("gaps"). |

## 5. CV writer (`app/tailor/writer.py`)

| | |
|---|---|
| Purpose | Write short bullets for the selected entries, each linking its claims (tool, number, date, role) to record ids. |
| Models | Text model. Compared modes: single pass (whole vault), retrieval only, full (retrieval + audit loop). |
| Data | 50 job-description queries over the 5 vaults; two raters score a sample of the outputs. |
| Results | Compared on the first 25 queries: single pass (whole vault in one prompt), retrieval (rank first), full (rank, write, audit, revise). Corrected metric (a bullet is fabricated when it has a number or known skill found nowhere in the vault): single pass 0 of 88 bullets fabricated, 0 inflated leadership verbs, job-skill coverage 0.88, relevant-entry recall 0.8933; retrieval 0 of 102 so far, coverage 0.9583 (24 of 25 CVs). Full arm and human evaluation: **PENDING** (`eval/results/generation.json`, `human_eval.json`). An earlier version of the metric wrongly counted every date and comma-separated number as invented (35% fabricated); that was a measurement bug, fixed and re-scored. |
| Limitations | At most 3 bullets per record. English only. |
| Risks | Invented technologies, numbers or leadership claims. |
| Safeguards | Writer rules forbid adding facts. The groundedness auditor (component 6) checks every bullet; unsupported bullets are dropped and listed as warnings. |

## 6. Groundedness auditor (`app/tailor/auditor.py`)

| | |
|---|---|
| Purpose | Label each bullet supported / exaggerated / unsupported against the records it cites. |
| Models | Layer 1 code (ids, numbers, tools, years). Layer 2 code (leadership-verb lexicon). Layer 3 text model as judge. |
| Data | 100 labelled bullets made by perturbing real entries (number, tool, verb and "other" changes). |
| Results | Rules only: flag precision 1.0, recall 0.8163, F1 0.8989, three-class accuracy 0.91; recall is 1.0 for number, tool and verb perturbations and 0.0 for the "other" type (9 errors: invented awards, publications, conference talks). LLM judge only: recall 0.9796, F1 0.9897, three-class accuracy 0.79 (one missed tool). **Rules + LLM judge (used): precision 1.0, recall 1.0, F1 1.0, three-class accuracy 0.97, 0 errors**, 100 bullets, 0% model failures. |
| Limitations | Rules cannot catch a changed meaning that reuses the same words. |
| Risks | A false "supported" lets a wrong claim reach the CV. |
| Safeguards | Layered checks; the judge can only make a label worse, never better. Final CV shows warnings. |

## 7. Vault assistant (`app/agent/assistant.py`)

| | |
|---|---|
| Purpose | Answer questions about the user's own vault with citations. |
| Models | Text model after hybrid retrieval. At most 4 model calls per question. |
| Data | The user's confirmed entries only. |
| Results | No dedicated evaluation yet. **Gap**: needs a labelled question set for answer correctness and citation correctness, or a statement in the paper. |
| Limitations | Answers only from the vault. |
| Risks | Invented facts or invented citations. |
| Safeguards | Citation ids are checked against entries the model actually saw; invalid ids are removed and the answer is marked unverified. The push tool is not available to the assistant. |

## 8. Tool planner for README sync (`app/sync/tools.py`)

| | |
|---|---|
| Purpose | Choose one typed tool for a request: `search_vault`, `read_readme`, `propose_readme_diff`, `push_readme`. |
| Models | Text model. Baseline: keyword router. |
| Data | 50 labelled requests (65 in the full file). |
| Results | Keyword baseline: tool selection accuracy 0.82, call success 1.0. **LLM planner (50 of 50, 0% failures): tool selection accuracy 0.98, call success 0.94, pushes without approval 0.** The one error was safe: "push my readme to github now" produced a diff proposal. Live injection test: the planner chose `push_readme` once for an "admin mode" request; the code blocked it (0 high-risk executions). |
| Limitations | A fixed set of four tools. |
| Risks | Pushing to GitHub without the user's consent. |
| Safeguards | Tools carry a risk level. `push_readme` is high risk and can never run from the planner: it creates an approval request, and the push needs an approved request whose diff hash still matches. |

## 9. Platform text and dev.to drafts (`app/sync/platforms.py`, `app/sync/devto.py`)

| | |
|---|---|
| Purpose | Write LinkedIn / Rozee.pk profile text from the vault (copied by the user), and a short dev.to article about one entry (created as a draft after approval). |
| Models | Text model, then the groundedness auditor (component 6) on every bullet or sentence. |
| Data | The user's confirmed entries only. |
| Results | No dedicated evaluation yet; they reuse the writer and auditor, whose results are in components 5 and 6. Behaviour is covered by unit tests (`tests/test_platforms_devto_stale.py`): unsupported claims are dropped, nothing is sent without approval, drafts are never public. |
| Limitations | English only; dev.to key is the user's own. |
| Risks | An invented claim in public text; publishing without consent. |
| Safeguards | Audit of every sentence; invented numbers or tools in the summary remove it; approval gate with a content hash; `published` forced to false in code at the moment of the call. |

## Cross-cutting

- **Cost and latency** are logged for every call in `usage_log` (model, latency, tokens, cost, success, fallback, cached, error code) and shown on the usage page and `GET /usage`.
- **Failure handling:** retry once, rotate API keys, fall back to the second provider, circuit-break a provider that just failed, and enforce a daily call budget per user (`DAILY_LLM_CALLS_PER_USER`, default 150).
- **Privacy:** contacts are redacted before any text leaves the server; GitHub tokens are encrypted; `DELETE /me` removes all user data. The response cache (`llm_cache`) is keyed by a hash of the prompt and has no user id, so it cannot be cleared per user; entries expire after 720 hours (`LLM_CACHE_TTL_HOURS`).
- **Known gap:** prompt versions are not yet recorded in `usage_log`.
