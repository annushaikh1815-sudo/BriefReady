# Put BriefReady online (about 10 minutes, free)

## Render.com (recommended)
1. Push this folder to a **public GitHub repository** (the `.gitignore` already keeps your database and `.env` out).
2. On render.com: **New → Blueprint** (or **New → Web Service**), connect the repository.
   - Blueprint: Render reads `render.yaml` for you.
   - Web Service: Build `pip install -r requirements.txt`, Start `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`.
3. In **Environment**, add `GEMINI_API_KEY` (optional; without it the app runs in offline mode).
4. Open the URL Render gives you. `/health` should show `{"ok": true}`.

## Good to know
- **Free hosting forgets data.** SQLite lives on the server's disk; on the free plan it is wiped on every redeploy or restart. That is fine for a demo (use *Run guided demo*), and the privacy story stays simple. For lasting data, add a Render Disk and set `BRIEFREADY_DB=/var/data/briefready.db`.
- **Free instances sleep** after about 15 minutes. Open the link a minute before your demo.
- **Visitors are separated.** Each browser gets a private random id (cookie); nobody can open anyone else's project. Client and sign-off links are the only public pages, each protected by a long random token that you can revoke.
- **Keep one worker** (`--workers 1`) because SQLite is a single-file database.
- Railway / Fly / any host that runs `gunicorn` works the same way; the `Procfile` is included.

## Run locally
```bash
pip install -r requirements.txt
python app.py        # http://127.0.0.1:5000
python eval.py       # tests + evidence-integrity check
python check_ai.py   # proves the Gemini path works with your key
```

## Public repo + commit history (rule: judges can check when the work was done)
```bash
gh auth login                      # once
./publish.sh briefready            # runs the tests, then creates a PUBLIC repo and pushes
```
Commit as you work, one feature per commit, each member under their own git name. Do not rewrite or backdate history.
GitHub Actions (`.github/workflows/ci.yml`) runs `python eval.py` on every push, which gives you a green check judges can see.

## Prove the deployment works
```bash
python scripts/smoke_deployed.py https://your-app.onrender.com
```
Save the output (and a screenshot of the site) with your submission. Put the live URL and repo URL at the top of `README.md`.

## Docker (any host that runs containers)
```bash
docker build -t briefready . && docker run -p 8080:8080 -e GEMINI_API_KEY=... briefready
```
