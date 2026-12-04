# Experience Vault: User Guide and Deployment Runbook

Live app: https://experience-vault-seven.vercel.app/ . API: https://experience-vault.onrender.com (`/health`, interactive docs at `/docs`).
The API runs on a free plan, so the first request after a quiet period takes 30 to 60 seconds while it wakes up.

# Part A. User guide

## A1. What the product does

Experience Vault keeps your experience in one place. You import evidence (a CV, GitHub repositories, certificates, pasted text), check what
was found, and the product then writes a CV for a job, updates your GitHub profile README, writes text for LinkedIn and Rozee.pk, drafts a
dev.to article, and answers questions about your vault. Every generated claim is checked against your own entries, and nothing is published
anywhere until you approve it.

## A2. Getting started

1. Open the app and choose **Sign up**. Use an email and a password. Log in the same way next time.
2. The **Home** page shows four steps. Your next step is highlighted.
3. Open **My details** and add your phone, city and links, so they print at the top of your CV.

## A3. Import your evidence (step 1, "Import")

| You have | What to do |
|---|---|
| A CV (PDF or DOCX, up to 10 MB) | Upload it on the Import page |
| Text (project description, README, certificate text) | Paste it (at least a full sentence) |
| Public GitHub repositories | Enter your GitHub username; repositories are read from GitHub |

Importing the same file again does nothing and uses no model call. Emails and phone numbers are removed before text is sent to a model.
If a model provider is busy you will see a message that says what went wrong and what to do; your vault is not changed.

## A4. Review what was found (step 2, "Review")

Each found item appears as a pending entry with its title, dates, tech stack and the quote it came from. Fix anything wrong, then press
**Confirm**. Only confirmed entries are used anywhere in the product. Fields the text did not state are listed as missing: fill them in or leave them empty.

If a new entry looks like one you already have, the product shows the match instead of merging it. If two records disagree (dates, role),
the two values appear side by side and you choose one or keep both.

## A5. Create a CV for a job (step 3, "Create a CV")

1. Paste the full job advert, including its requirements.
2. Press the create button. The product selects your most relevant entries, writes short bullets, and checks every bullet against the
   entries it cites. Bullets it cannot support are left out and listed with the reason. Skills the job asks for that your entries do not
   show are listed as gaps.
3. Download as **PDF** or **DOCX**. Education and certificates are copied exactly as you confirmed them.

## A6. Update your GitHub profile (step 4, "GitHub profile")

1. Create a fine-grained GitHub token for your profile repository (named like your username) with *Contents: read and write*. Save it on the page; it is stored encrypted.
2. Press **Draft README change**. You see a diff of exactly what would change.
3. **Approve** or **Reject**. After approving, press **Publish to GitHub**. If the README on GitHub changed in the meantime, the publish is refused and you draft again.

## A7. Other platforms (step 5)

- **LinkedIn and Rozee.pk:** these sites do not let other apps edit your profile. Choose the site, optionally paste your current text, and press **Suggest text**. You see your text and the suggestion side by side, a list of what to change, and anything left out because your vault does not support it. Copy it into the site yourself.
- **dev.to draft:** save your dev.to API key, choose one confirmed entry, and press **Write article draft**. Read the exact text, approve it, then press **Create draft on dev.to**. The article is created as a private draft; the product never publishes it.

## A8. Other pages

| Page | Use |
|---|---|
| Home | Progress, and a warning when a CV may be out of date because you added entries after making it |
| Your vault | Everything you have, by kind |
| Ask your vault | Ask a question; the answer cites your entries, and invalid citations are removed and flagged |
| Usage and activity | Model calls, cost, today's call budget, and a log of actions |

## A9. Your data

You can delete your account data at any time (`DELETE /me`, or the account control in the app). Stored tokens are deleted with it.

## A10. Problems you may see

| Message or symptom | Meaning and fix |
|---|---|
| "Waking up" / slow first request | The free API sleeps; wait up to a minute |
| "Daily limit reached" | Per-user budget of live model calls (default 150 a day); cached answers do not count. Try tomorrow |
| Provider busy, rate limited or out of quota | The product already tried the fallback provider. Try again in a few minutes |
| "Your vault has no confirmed entries" | Confirm entries on the Review page first |
| GitHub: token missing, rejected or repository not found | The message says which; follow its hint |

---

# Part B. Deployment runbook

## B1. Architecture of the deployment

| Part | Service | Source |
|---|---|---|
| Web app | Vercel (static Vite build) | `frontend/`, root directory set to `frontend` |
| API | Render web service, Docker | root `Dockerfile`, health check `/health` |
| Database | Supabase Postgres (session pooler) | tables are created on first start |
| Models | Groq and Gemini hosted APIs | keys in service secrets |

## B2. Configuration (environment variables)

Never commit real values. `.env` is in `.gitignore`; `.env.example` lists every variable with a safe default.

| Variable | Purpose | Notes |
|---|---|---|
| `DATABASE_URL` | Database | `sqlite:///./vault.db` locally; the Supabase session-pooler URI in production (URL-encode special characters in the password) |
| `SECRET_KEY` | Signs login tokens, encrypts stored tokens | long random text; changing it logs everyone out and makes stored tokens unreadable |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | Model providers | several keys may be comma separated: the next key is used when one is rejected or out of quota |
| `LLM_PRIMARY`, `LLM_FALLBACK` | Provider order | default `groq`, `gemini` |
| `GROQ_MODEL`, `GEMINI_MODEL` | Model names | default `openai/gpt-oss-120b`, `gemini-3.8-flash` |
| `EMBEDDER` | `bge` or `hashing` | the free API instance has 512 MB, so the hosted demo uses `hashing`; reported evaluation results use `bge` |
| `CORS_ORIGINS` | Allowed browser origins | exactly the Vercel URL, comma separated, no trailing slash |
| `ALLOW_HEADER_AUTH` | Test-only login bypass | must be `0` in a deployment |
| `DAILY_LLM_CALLS_PER_USER` | Budget | default 150 |
| `PRICE_IN_PER_M`, `PRICE_OUT_PER_M` | Cost accounting | per million tokens |
| `VITE_API_URL` | Frontend build setting | baked in at build time: redeploy after changing it |

## B3. Run locally

```
python -m venv .venv
.venv\Scripts\activate                 # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                 # then add GROQ_API_KEY and/or GEMINI_API_KEY and a SECRET_KEY
uvicorn app.api:app --port 8000
cd frontend && npm install && npm run dev      # http://localhost:5173
```

## B4. Run everything with Docker (one command)

```
cp .env.example .env                   # add keys
docker compose up --build              # web http://localhost:8080 , API http://localhost:8000/docs
```

Other profiles: `docker compose --profile test run --rm tests` (tests) and `docker compose --profile eval run --rm eval` (evaluation).

## B5. Tests and continuous integration

```
python -m pytest -q tests              # no network, no keys: the model is replaced by a mock
```

GitHub Actions (`.github/workflows/ci.yml`) runs the backend tests, builds the frontend, and builds both Docker images on every push to `main` and every pull request.

## B6. Deploy or redeploy

1. **Database.** Supabase: create a project, copy the *Session pooler* connection string, put your password in it.
2. **API on Render.** New web service from the GitHub repository, runtime Docker. Add the variables from B2 as environment variables (secrets for keys and `SECRET_KEY`). Render supplies `PORT`; the image reads it. Health check path `/health`. Deploy.
3. **Web app on Vercel.** Import the repository, root directory `frontend`, set `VITE_API_URL` to the Render URL (no trailing slash), deploy.
4. **CORS.** Put the Vercel URL into `CORS_ORIGINS` on Render and redeploy the API.
5. **Check.** Open `<api>/health`; open `<api>/health/providers` to see that every key and model is accepted; sign up in the app and import a short text.

Updating: push to `main`; Render and Vercel rebuild from the repository. If the schema changes, check the logs after the first start.

## B7. Operations

| Task | How |
|---|---|
| Is it up? | `GET /health` |
| Are the model keys fine? | `GET /health/providers` (no quota used; shows each key by its last four characters) |
| Add or replace a model key | Edit the variable on Render (comma-separate keys) and redeploy |
| See model cost, latency, failures | The Usage page, or `GET /usage`; per-call rows are in the `usage_log` table |
| See who did what | `GET /audit`, or the `audit_events` table |
| A user asks to be deleted | `DELETE /me` as that user |
| Rotate `SECRET_KEY` | Change it, redeploy; every user logs in again and must re-save GitHub and dev.to tokens |

## B8. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Browser says blocked by CORS, or the app cannot reach the server | `CORS_ORIGINS` does not match the Vercel URL exactly, or the free API is still waking up |
| Login works, then returns to the login page | `SECRET_KEY` changed or differs between restarts |
| Database error on start | Direct connection used instead of the session pooler, or an unencoded password |
| Every model call fails | `GET /health/providers`: wrong key, model not offered, or quota exhausted (HTTP 429). Add another key or wait for the reset |
| `/health` says `hashing` instead of `bge` | Expected on the free instance; use `bge` only where memory allows |
| Changed `VITE_API_URL` but nothing changed | It is baked in at build time: redeploy the frontend |

## B9. Known limits

- The free API plan sleeps when idle and has little memory, so the hosted demo uses hashing embeddings.
- Model calls are rate limited by the product itself to stay inside free tiers; a per-user daily budget applies.
- LinkedIn and Rozee.pk cannot be written to by any app; the product only prepares text.
