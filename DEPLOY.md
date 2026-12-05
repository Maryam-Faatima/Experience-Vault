# Deploying Experience Vault: Render (API) + Supabase (database) + Vercel (React app)

Order: Supabase, then Render, then Vercel, then one small fix-up (CORS). Keep a text file of the values you create.
The live deployment uses exactly this setup (see the links in README.md). Hugging Face Spaces is no longer used: Docker
Spaces became a paid feature, so `deploy/huggingface/` is kept only as history.

## 1. Supabase (free Postgres)
1. supabase.com, New project, pick a region near you, set a database password (save it).
2. Project Settings, Database, Connection string, choose **Session pooler** (the direct connection is IPv6 only).
3. Copy the URI and put your password in it:
   `postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`
   This is your `DATABASE_URL`. Tables and new columns are created automatically on first start. If the password has
   special characters (`@ : / ?`), URL-encode them (`@` becomes `%40`).

## 2. Render web service (API)
1. render.com, New, Web Service, connect the GitHub repository, **Runtime: Docker** (it uses the root `Dockerfile`),
   instance type **Free**.
2. Environment variables (mark keys and `SECRET_KEY` as secrets):
   - `DATABASE_URL` (from step 1)
   - `SECRET_KEY` (long random text; it signs login tokens and encrypts stored GitHub tokens. If you change it later,
     everyone must log in again)
   - `GEMINI_API_KEY`, `GROQ_API_KEY` (several keys can be comma-separated; the router rotates on rate limits)
   - `EMBEDDER=hashing` (the free instance has 512 MB, too little for BGE; evaluation results use `bge` locally)
   - `CORS_ORIGINS=https://<your-app>.vercel.app` (fill in after step 3; several origins can be comma-separated)
   - `ALLOW_HEADER_AUTH=0` (leave it off in a deployment)
   - optional: `GITHUB_TOKEN` (raises GitHub's rate limit from 60 to 5,000 requests an hour)
   Render supplies `PORT`; the image reads it.
3. Health check path: `/health`. Deploy. The first build takes a few minutes.
4. Open `https://<service>.onrender.com/health` (and `/health/providers` to see that every key and model is accepted).
   A free instance sleeps after a quiet period; the first request afterwards takes 30 to 60 seconds.

## 3. Vercel (React app)
1. vercel.com, Add New, Project, import the repository, set **Root Directory** to `frontend`. The framework is detected
   as Vite.
2. Environment variable: `VITE_API_URL=https://<service>.onrender.com` (no trailing slash).
3. Deploy. `frontend/vercel.json` makes page reloads on routes like `/vault` work.

## 4. CORS fix-up
Copy the Vercel URL into `CORS_ORIGINS` on Render and redeploy the API. Vercel preview deployments get their own URLs;
add them too if you want to test those.

## 5. Updating
Push to `main`: Render and Vercel rebuild from the repository on their own. GitHub Actions (`.github/workflows/ci.yml`)
runs the backend tests, builds the frontend and builds both container images on every push and pull request.
`docs/ci-deploy-job.yml` is an optional extra job that calls a Render deploy hook.

## Run locally instead
```
pip install -r requirements.txt
uvicorn app.api:app --port 8000        # reads .env itself
cd frontend && npm install && npm run dev
```
or `docker compose up` (sets `PORT=8000`). For real BGE embeddings build with `--build-arg WITH_BGE=1`.

## Troubleshooting
- Browser says "blocked by CORS" or the app says it cannot reach the server: `CORS_ORIGINS` does not exactly match the
  Vercel URL (scheme included, no trailing slash), or the API is still waking up.
- Login works and then sends you back to login: `SECRET_KEY` changed or differs between restarts.
- Database errors on start: the Supabase URL uses the direct connection or has an unencoded password.
- `VITE_API_URL` is baked in at build time. After changing it in Vercel you must redeploy.

## Known limits (be honest about them in the demo)
- Free Render instances sleep and have 512 MB of memory, so the hosted demo uses the hashing embedder.
- Model calls are rate limited client-side to stay inside the free tiers (see the budget settings in the main README).
