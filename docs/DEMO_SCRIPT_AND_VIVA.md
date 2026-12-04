# Experience Vault: live demo script and viva preparation

Target length: about 7 minutes of demo, then questions. Everyone presents a part; everyone must be able to answer questions on every part.
Rubric Stage G (demo and viva) needs: a working live demo, at least 2 failure cases, and an individual viva. A member who is absent scores zero.

## Before the demo (do this 15 minutes earlier)

| Check | How |
|---|---|
| Wake the API | Open https://experience-vault.onrender.com/health until it answers (first call takes 30 to 60 s) |
| Provider keys fine | Open `/health/providers`; both providers should show OK |
| Demo account ready | Sign in once; the vault should hold about 6 confirmed entries (2 jobs or internships, 3 projects, 1 education) including **no Kubernetes** |
| Local fallback copy | `uvicorn app.api:app --port 8000` and `npm run dev` ready in case the internet fails |
| GitHub test repository | A throwaway profile repository (named like the username) with a fine-grained token (Contents: read and write) |
| Job advert | Keep a pasted job advert that asks for Python, FastAPI, Docker **and Kubernetes** in a text file |
| Backup | Short screen recording of the whole flow |

## Flow (7 minutes)

| Min | Presenter | Screen | Say |
|---|---|---|---|
| 0:00 | A | Home | One sentence: developers keep experience in many places; Experience Vault keeps one verified vault and only writes what the evidence supports |
| 0:30 | A | Import | Upload a CV PDF. Mention contacts are removed before any model call. Show the entries appear as **pending** |
| 1:15 | A | Review | Fix one field, press **Confirm**. Say: only confirmed entries count as evidence |
| 1:45 | B | Your vault | Show a duplicate proposal and a conflict (two values for one date) shown side by side |
| 2:15 | B | Create a CV | Paste the job advert, create the CV. Show bullets, **verified skills**, and the **gap** list (Kubernetes is listed as a gap, not claimed) |
| 3:15 | B | **Failure case 1** | See below: the auditor removes an unsupported claim |
| 4:00 | C | GitHub profile | Draft README change, show the diff, approve, publish. Say: the planner can never publish; only the approved button can |
| 4:45 | C | **Failure case 2** | See below: a provider fails and the product keeps working, or a stale approval is refused |
| 5:30 | C | Other platforms | Show LinkedIn text next to current text with the checklist; say sites do not allow third-party writes, so the product only prepares text. Mention the dev.to private draft |
| 6:00 | A | Home | Show the stale-CV warning, then the Usage page (calls, cost, failures). Show `/observability` for p50/p95, fallback rate and prompt versions |
| 6:30 | A | Slide | One slide with results: extraction 0.9971, hybrid retrieval R@5 0.9133, auditor rules+LLM F1 1.0, planner 0.98 vs 0.82, fabricated bullets (final figure from the report) |

## Failure case 1: unsupported claim is stopped (the auditor)

1. Use the job advert that asks for Kubernetes. Your vault has none.
2. In the CV result, show the gap list ("Kubernetes: not in your vault") and, under warnings, any bullet the auditor removed with its reason.
3. If the model happens to write nothing unsupported, show the guaranteed version: run the offline check on screen:
   `python -m eval.robustness` and point at `fabrication_block_rate 1.0` (30 of 30 invented tools, numbers, years and roles blocked; 0 of 10 faithful bullets rejected).
4. Say: the model proposes, the code checks. The check does not depend on the model behaving.

## Failure case 2: a provider fails and the product still works (fallback and honest errors)

Do this on the local copy so no production key is touched.
1. Edit the local `.env`: set `GROQ_API_KEY=wrong`, restart the API.
2. Create a CV. It succeeds through Gemini. Open `/observability`: `fallback_rate` is above 0 and the error codes list the rejected key. Open `/health/providers`: Groq shows the rejected key with a hint.
3. Then set both keys wrong and repeat: show the single clear error that lists **each provider's reason** and a hint, and that your vault was not changed.
4. Restore the key.

Spare failure case (use if time or the internet fails): create a README draft, edit the README on GitHub, then try to publish. The publish is refused because the draft no longer matches the file on GitHub, and you must draft again. It shows that approval is tied to the exact diff.

## If something breaks during the demo

| Problem | Do this |
|---|---|
| API still waking up | Say it is a free plan, open `/health`, wait; switch to the local copy if it takes more than a minute |
| Model quota exhausted | This is itself failure case 2: show the error message and hint, then show the cached or recorded result |
| Internet down | Local copy plus the screen recording |
| A page errors | Read the error aloud: every error shows code, cause and hint, which is a designed feature |

## Viva preparation

Every member answers about the whole product. Practise the questions below out loud. Short, honest answers beat long ones.

### Product and design
1. What problem does it solve and who is the user? (A developer whose experience lives in a CV, GitHub, LinkedIn; the product keeps one verified source and generates from it.)
2. Why not just ask a model to write the CV? (A model can invent a number, tool or role, and nothing in a plain prompt stops it. Our audit checks every bullet against its cited evidence, and 30 of 30 deliberately invented claims were blocked in the offline test. On our synthetic test set the writer model itself rarely invented anything, so the audit is a safety net; say that honestly. Add the final figures from the evaluation report.)
3. Why an approval gate? (Writing to GitHub changes a public profile. The user sees the exact diff; approval is tied to its hash; the push tool cannot run from the planner.)
4. Why can't LinkedIn and Rozee.pk be written to? (They offer no write API for third parties; the product prepares text and a checklist.)
5. What changed from the Assignment 3 proposal? (Embeddings stored in the database instead of Chroma; React instead of Streamlit; no local Qwen/Ollama comparison; the three missing features were built later. Be ready to say why: free hosting limits and time.)

### AI components
6. Which parts use a model and which are plain code? (Extraction, JD parsing, writer, audit judge, planner, assistant use models; dedup keys, ranking weights, the rules auditor, redaction, impact-number check, approval and push are code. See `docs/ARCHITECTURE.md`.)
7. How does hybrid retrieval work? (BM25 and BGE dense ranks combined by reciprocal rank fusion, k = 60. R@5 0.9133 vs 0.89 BM25 and 0.8833 dense.)
8. How does the auditor work? (Three layers: rules for numbers, tools, years, leadership verbs and record ids; an LLM judge that can only make the label worse; revision rounds, maximum two. Rules + LLM F1 1.0, 3-class 0.97; rules alone 0.8989, LLM alone 0.9897 but 3-class 0.79.)
9. Why is the extraction score so high? (The labelled set is synthetic and seeded, so it is close to the ceiling; I would not claim it for arbitrary CVs. Regex baseline is 0.4045.)
10. Why did the LLM duplicate judge do worse than embeddings alone? (F1 0.7341 vs 0.8611. We report it as a negative result. Before the viva read `app/vault/dedup.py` and the error examples in `eval/results/dedup.json`, and be ready to say in one sentence which kind of pair the judge got wrong and how the product uses the judge.)
11. How do you handle prompt injection? (Prompts say the text is data; code enforces the limits. Live: model followed an injected "add as skill" 1 of 8 times in extraction and 2 of 6 in job parsing; effects are contained by the confirm step, by the auditor, and by the planner being unable to run the push tool. Offline: 0 of 7 dangerous planner actions executed, 15 of 15 judge-targeted injections blocked.)
12. What is the known limit of the auditor? (It checks bullets against the vault, not the vault against reality. A false claim in a confirmed entry passes; the confirm step is the protection.)

### Engineering
13. How is API usage controlled? (Cache, daily budget, local rate limiter, one retry, circuit breaker, key rotation, fallback provider, retrieval first.)
14. How do you know which prompt produced a result? (Every call is logged with `task@hash-of-system-prompt`; editing a prompt changes the id; `/observability` reports p50/p95, failure and fallback rate per version.)
15. Where are secrets kept? (Environment variables on Render and Vercel; `.env` is git-ignored; GitHub tokens are encrypted with a key derived from `SECRET_KEY`.)
16. What does CI do? (Runs the tests with a mock model and no network, builds the frontend and both Docker images.)
17. How do you delete a user's data? (`DELETE /me` removes the vault, generated documents, drafts, usage and audit rows, stored tokens and the account. The shared response cache has no user id and expires after 30 days.)

### Evaluation
18. What did you compare? (Regex vs LLM extraction; BM25 vs dense vs hybrid retrieval; fuzzy vs embeddings vs LLM judge for duplicates; rules vs LLM vs both for the auditor; keyword router vs LLM planner; single pass vs retrieval vs full pipeline for generation.)
19. What are the limits of your evaluation? (Synthetic labelled data; datasets under 100 for some tasks; generation compared on 25 queries because of free quota; one model family; human evaluation with two raters.)
20. What would you do next? (Real users' CVs as a test set, a second model for comparison, measuring time saved, drift report.)

## Roles (fill in)

| Part | Presenter | Backup |
|---|---|---|
| Import, review, vault | | |
| CV, auditor, evaluation | | |
| GitHub sync, other platforms, deployment | | |

Rehearse twice with a timer. Each person should also be able to open any page of the code and explain what it does.
