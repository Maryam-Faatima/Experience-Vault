# Deploying Experience Vault: Hugging Face (API) + Supabase (database) + Vercel (React app)

Order: Supabase, then Hugging Face, then Vercel, then one small fix-up (CORS). Keep a text file of the values you create.

## 1. Supabase (free Postgres)
1. supabase.com, New project, pick a region near you, set a database password (save it).
2. Project Settings, Database, Connection string, choose **Session pooler** (not Direct: Hugging Face has no IPv6).
3. Copy the URI and put your password in it:
   `postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`
   This is your `DATABASE_URL`. Tables are created automatically on first start. If the password has special characters
   (`@ : / ?`), URL-encode them (`@` becomes `%40`).

## 2. Hugging Face Space (API)
1. huggingface.co, New Space, SDK **Docker**, hardware **CPU basic (free)**.
2. Space, Settings, Variables and secrets. Add as **Secrets**:
   - `DATABASE_URL` (from step 1)
   - `SECRET_KEY` (long random text; it signs login tokens and encrypts stored GitHub tokens. If you change it later, everyone must log in again)
   - `GEMINI_API_KEY`, `GROQ_API_KEY`
   Add as **Variables**:
   - `EMBEDDER=bge`
   - `CORS_ORIGINS=https://<your-app>.vercel.app` (fill in after step 3; several origins can be comma-separated)
   - `ALLOW_HEADER_AUTH=0` (leave it off in a deployment)
3. Push the code to the Space:
   ```
   git clone https://huggingface.co/spaces/<username>/<space-name> hf-space
   # copy the repo into hf-space: app, eval, tests, samples, Dockerfile, requirements.txt (not frontend, .git, .env)
   copy deploy\huggingface\SPACE_README.md hf-space\README.md      (Mac/Linux: cp)
   cd hf-space
   git add . && git commit -m "Deploy Experience Vault API" && git push
   ```
   Use a Hugging Face access token with write permission as the password.
4. Wait for the build (the first one takes several minutes: torch plus the BGE model). Then open
   `https://<username>-<space-name>.hf.space/health`. You want `"embedder":"bge"`. If it says `hashing`, check the build log.
   Free Spaces sleep after about 48 hours idle and wake on the next request (30 to 60 seconds).

## 3. Vercel (React app)
1. Push the repo to GitHub (it already is).
2. vercel.com, Add New, Project, import the repo, set **Root Directory** to `frontend`. The framework is detected as Vite.
3. Environment variable: `VITE_API_URL=https://<username>-<space-name>.hf.space` (no trailing slash).
4. Deploy. `frontend/vercel.json` makes page reloads on routes like `/vault` work.

## 4. CORS fix-up
Copy the Vercel URL into the Space variable `CORS_ORIGINS` and restart the Space. Vercel preview deployments get their own
URLs; add them too if you want to test those.

## Troubleshooting
- Browser says "blocked by CORS" or the app says it cannot reach the server: `CORS_ORIGINS` does not exactly match the
  Vercel URL (scheme included, no trailing slash), or the Space is still waking up.
- Login works and then sends you back to login: `SECRET_KEY` changed or the Space restarted with a different value.
- Database errors on start: the Supabase URL uses the Direct connection or has an unencoded password.
- `VITE_API_URL` is baked in at build time. After changing it in Vercel you must redeploy.

## Known limits (be honest about them in the demo)
- Free Hugging Face disk is wiped on restart; that is why data lives in Supabase.
- Model calls are rate limited client-side to stay inside the free tiers (see the budget settings in the main README).
