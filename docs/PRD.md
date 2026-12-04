# Experience Vault: Product Requirements Document

Track: Pure Product. Course: AI-4009 Generative AI, Section B. Supervisor: Dr. Akhtar Jamil.
Team: Eman Ul Huda (23i-2559), Maryam Fatima (23i-0788), Iman Suleiman (23i-0618).

## 1. Problem

A developer's experience lives in several places: a CV, GitHub repositories, certificates and a profile README. The copies drift apart,
every job application needs a new tailored CV, and a CV written quickly often claims things the records do not support.

## 2. Product

Experience Vault imports a developer's CV, GitHub repositories and certificates into one verified vault, builds job-tailored CVs in which every
claim traces to evidence, answers questions about the vault, and keeps a GitHub profile README in sync behind an approval gate.

## 3. Users

| User | Need |
|---|---|
| Student or early-career developer applying for internships | A tailored one-page CV per job in minutes, without invented claims |
| Developer with several CV versions and a stale GitHub profile | One place that holds the truth and updates the profile README |

## 4. Features and acceptance criteria

| ID | Feature | Acceptance criteria |
|---|---|---|
| F0 | Accounts | A user can sign up, log in and log out. Passwords are stored hashed. Another user's data is never returned. `DELETE /me` removes all of the user's data. |
| F1 | Import and extraction | A PDF, DOCX or pasted text produces staged entries with title, kind, dates and tech stack. Importing the same file again makes no model call. Public GitHub repositories can be imported by username. Entries with missing fields list what is missing. Emails and phone numbers are not sent to a model. |
| F2 | Vault, duplicates and conflicts | No entry enters the vault until the user confirms it. A near-duplicate is shown as a match, not merged silently. Conflicting fields (dates, roles) are listed side by side and the user picks one or both. |
| F4 | Job-tailored CV | Given a job description, the product selects relevant entries, writes bullets, and exports PDF and DOCX. The CV page shows which job skills have no evidence. |
| F3 | Platform outputs | Copy-ready LinkedIn and Rozee.pk text is produced from confirmed entries with a side-by-side view and a change checklist, because those platforms have no public write access; nothing is written to them. One confirmed entry can be turned into a dev.to article: the user reads the exact text, approves it, and only then an unpublished draft is created. The app can never publish publicly. Sentences the entry does not support are dropped and listed. |
| F5 | Groundedness check | Every bullet is checked against its cited records. A bullet whose number, tool or year is not in the record is not shown in the CV. Leadership verbs need evidence of leadership. Dropped bullets are listed with the reason. |
| F6 | README sync | The product proposes a diff for the GitHub profile README. Nothing is written to GitHub until the user approves that exact diff. If the diff changes after approval, the push is refused. |
| F7 | Vault assistant | A question about the vault is answered from the user's confirmed entries with citations. Citations that do not match a retrieved entry are removed and the answer is marked unverified. The assistant cannot push to GitHub. |
| F9 | Staleness alerts | Entries added or edited after a CV was generated are flagged against that CV, with whether they match the job and a specific suggestion (supervisor feedback). Computed by code, no model call. |
| F8 | Usage and audit | The user can see their model calls today, cost, and an audit log of actions. |

## 5. Non-functional requirements

| Area | Requirement | Where verified |
|---|---|---|
| Reliability | If the primary model provider fails, the fallback is used; if both fail the user sees a specific error and a hint, and the vault is unchanged | `tests/test_router_resilience.py`, `tests/test_key_rotation.py` |
| Cost | A per-user daily limit on live model calls (default 150); identical requests are answered from a cache | `app/llm/router.py` |
| Security | No secrets in the repository; GitHub tokens encrypted; JWT sessions; CORS limited to configured origins | `tests/test_auth.py`, `tests/test_deploy_config.py` |
| Safety | No external write without approval | `tests/test_sync.py` |
| Performance | Reported as median and 95th percentile latency per task, from the usage log | evaluation report |
| Portability | One command starts the whole system: `docker compose up --build` | `docker-compose.yml` |

## 6. Out of scope

Direct LinkedIn or Rozee.pk write access (no public API; handled by copy-ready text), collaborative vaults, mobile apps, paid plans, languages other than English.

## 7. Acceptance criteria from the approved proposal, and their status

| # | Criterion (Assignment 3 proposal, section 7) | Status |
|---|---|---|
| 1 | A user can add an entry from each of four input types (free text, README, GitHub repository link, certificate PDF) and review the extracted fields in under 30 seconds | text, file (PDF/DOCX) and GitHub import exist; timing **not yet measured** |
| 2 | Field-level extraction accuracy of at least 85% on the labelled test set, beating a regex baseline | **Met**: LLM 0.9971 vs regex 0.4045 on 60 documents, no failed calls (synthetic data, see AI card limits) |
| 3 | Retrieval recall@5 at least as good as keyword search | met: hybrid 0.9133 against BM25 0.89 |
| 4 | Manual review of 20 generated CVs: no unsupported achievement, unsupported sentences flagged | **Partly met**: automated check found 0 invented numbers or tools and 0 inflated leadership verbs in 190 bullets so far; the two-rater review sheet is **PENDING** |
| 5 | Nothing pushed to GitHub or dev.to without explicit approval on the diff screen | enforced and tested for both (`tests/test_sync.py`, `tests/test_platforms_devto_stale.py`) |
| 6 | CV exports open as PDF and DOCX; the deployed app runs within free-tier limits | export implemented in `app/tailor/export.py`; deployed on free tiers |

## 8. Success measures

Retrieval recall@5 of at least 0.9 for relevant entries; fabricated facts in generated CVs below 5%; zero pushes without approval; every
failed model call produces a user-readable error.
