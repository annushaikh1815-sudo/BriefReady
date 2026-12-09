# BriefReady: No proof, no promise.

> **Live app:** _add your deployed URL here after following `DEPLOY.md`, then run `python scripts/smoke_deployed.py <url>`_
> **Repository:** _add your public GitHub URL here (`./publish.sh` creates it)_
> **See the proof in 30 seconds:** open the app and press **▶ Demo**, **🛡 Verifier test** (an invented quote is rejected) or **📊 Evidence Lab**.

BriefReady turns a vague client message into a **Proof-Carrying Brief**.
Every *Confirmed* point carries a quote that **code (not AI) verified** inside the original text. Every gap becomes a ranked
question. After approval, every new request is flagged as **Added / Changed / Removed** for your decision.

## Run it (2 minutes)
```bash
pip install -r requirements.txt
python app.py            # open http://127.0.0.1:5000
```
Windows: double-click `run.bat`. Mac/Linux: `./run.sh`.
No API key is needed: **offline mode** (rule-based) works out of the box. To switch on Gemini, copy `.env.example` to `.env` and set `GEMINI_API_KEY`.

## What is inside
| Feature | Where |
|---|---|
| Side-by-side review, click a card to highlight the exact quote | Review tab |
| Verified Evidence (`✓ Verified at characters X–Y`), fake quotes downgraded | `extract/verifier.py` |
| Editable brief, checklist, ranked questions (max 6) with "Why it ranks here" | Brief / Questions tabs |
| Readiness Gate with countable breakdown and "Fix this" | Review tab |
| Client Reply Loop with history and diff | Client reply tab |
| Approval → immutable Version 1, ADDED/CHANGED/REMOVED alerts, Versions | Changes / History tabs |
| Client review link (no login, phone friendly, "help me decide" suggestions, revoke) | Questions tab |
| Scope creep meter + Change request note (your own rate and hours) | Changes tab |
| Contradiction and risky-phrase radar ("etc.", "like Amazon", "unlimited"...) | rule engine |
| Commonly forgotten items per project type (editable JSON) | `data/checklists.json` |
| Requirement Passport, Brief Health bar, Next-Step Coach | everywhere |
| Export (Markdown, printable page) with verification appendix | Export tab |
| Guided demo, onboarding, dark mode, autosaved draft, undo, delete all data | header / Export tab |
| Feedback widget + Evidence Lab (only real recorded numbers) | bottom of project / header |
| **NEW: Client Sign-off (proof of agreement)**: client opens a phone page, reads the approved brief with their own quotes, taps "I agree"; name, time and a fingerprint of the version are saved; a new version needs a new agreement | Review tab (after approval), `/a/<token>` |
| **NEW: Private workspace per visitor** (cookie), so a public site never shows one person's requests to another | `app.py` |
| **NEW: Smarter extraction**: budgets without a currency sign, festival deadlines ("before Diwali"), page lists, file formats, online ordering, mobile-friendly, no false "login" from "AWS account", questions are not read as promises | `extract/rules.py` |
| **NEW: Smarter replies and change alerts**: page lists, sharpened deadlines, "can we also have X and Y", "make the launch 1 March", "change the colours to blue" | `workflow.py`, `rules.detect_changes` |
| **Header buttons: ▶ Demo, 🛡 Verifier test, 📊 Evidence Lab, AI status** (also on the home page) | `static/app.js`, `/api/verifier-demo` |
| **Structural offline extraction**: reads sentence structure (want/need, modal, lists, negation, hedges, quantities, vague wording) instead of only keyword lists | `extract/semantic.py` |
| **Live Gemini proof**: probe, live runs, hostile message and tamper test, saved as `AI_CHECK_RESULT.md` | `check_ai.py`, `/api/ai-check` |
| **Evidence tooling**: user-testing report from real records, contributions table from git | `evidence_report.py`, `contributions.py`, `CODE_TOUR.md` |
| **NEW: Deploy ready** (gunicorn, Procfile, render.yaml, /health) | `DEPLOY.md` |

## How reliability works
1. **Gemini** (optional): structured JSON, temperature 0, one repair retry, 20 s timeout, backoff on 429/5xx.
2. **Rule engine** fallback if the AI is off, slow or returns bad output (labelled "Offline mode").
3. **Verifier** always runs last: no quote found in the message ⇒ the point can never be Confirmed.
4. Built-in samples are labelled **Sample**.

## Tests
```bash
python eval.py        # golden fixtures + all tests + "Evidence integrity" (must be 0)
python check_ai.py    # proves the Gemini path works with YOUR key (needs .env); writes AI_CHECK_RESULT.md
python evidence_report.py   # user-testing report from real records
python contributions.py     # who-did-what from git history
```

## Known limits (honest)
- Quote checking proves the wording exists, not that it was understood.
- Change matching is rule-based and can miss unusual phrasing; the user confirms every change.
- The Gemini path needs a real key and network. It is unit-tested with a fake transport; `python check_ai.py` runs it live and saves `AI_CHECK_RESULT.md`. **That file only exists once you have run it with your key.**
- Offline extraction now reads sentence structure, but it is still not a full grammar parser: English only, unusual phrasing can be missed, and the user confirms every point.
- User-testing results exist only after real sessions are logged (`USER_TESTING.md`); `USER_TESTING_RESULTS.md` says so when there are none.
- The sign-off page is a simple record of agreement, not a legal signature.
- Free hosting wipes the SQLite file on restart (see `DEPLOY.md`).
- Offline mode handles English best. Hindi-English text is kept verbatim and flagged for human review.
- Roadmap (not built): voice input, WhatsApp import, translation, SoW draft, timeline feasibility, integrations.

## AI disclosure
Built with AI assistance (Claude). Libraries: Flask, gunicorn, SQLite (standard library). Optional analysis service: Google Gemini.

## New in this version
- **X-Ray view**: the whole client message is colour-coded at once (green = confirmed, amber = unclear); click any phrase to open its card.
- Better offline extraction: bare budgets ("Budget is 25000"), festival or relative deadlines, page lists, mobile-friendly, online ordering, and no false login from "AWS account".
- One-tap **Resume** button on the home screen.
- Deploy files: `Procfile` + gunicorn (set `HOST=0.0.0.0`). Note: add per-user separation before hosting publicly.

More: `ARCHITECTURE.md` · `DEPLOY.md` · `USER_TESTING.md` · `CONTRIBUTIONS.md` · `DEMO.md`
