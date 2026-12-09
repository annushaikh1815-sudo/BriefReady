# Code tour and judge Q&A

One page per idea, so any team member can explain their part in 2 minutes. Line counts are approximate.

## The one idea
**No proof, no promise.** A point can be *Confirmed* only if its quote is found, by ordinary code, inside the client's message.
Everything else (rules, Gemini, the new structural extractor) only *proposes*; the verifier decides.

## Map of the code
| Piece | File | What it does in one sentence |
|---|---|---|
| Verifier | `extract/verifier.py` (93) | Normalises text (case, quotes, spaces, optionally punctuation) and finds the quote, keeping a map back to the *original* character positions. Not found means downgraded to Unclear. |
| Rule engine | `extract/rules.py` (579) | Regexes and word lists for the things the team knew in advance: dates, budgets, payments, pages, platforms, risky phrases, change detection. |
| Structural extractor | `extract/semantic.py` (608) | Reads sentence structure instead of vocabulary: want/need, modal, "with A, B and C", agent + verb, negation, hedges, quantities, and vague wording by frame. Only closed-class grammar words are listed. |
| Boost rules | `extract/boost.py` | Small fixes the base rules missed (bare budgets, festival deadlines, page lists). |
| Gemini layer | `extract/ai.py` (205) | REST call with a strict JSON schema, temperature 0, one repair retry, backoff, 20 s timeout; records the last success or failure for the AI badge. |
| Pipeline | `extract/__init__.py` | rules, then boost, then structural, then Gemini (optional), then verifier last. |
| Workflow | `workflow.py` (797) | Projects, questions, client replies, approval (immutable versions), change proposals, client sign-off with a hash, exports, evidence numbers. |
| Web app | `app.py` (390) | Flask routes, per-visitor cookie, ownership check on every project route, security headers. |
| UI | `static/app.js`, `templates/` | Plain JavaScript. `textContent` only, so pasted HTML stays text. |
| Proof tools | `check_ai.py`, `eval.py`, `evidence_report.py`, `contributions.py` | Live Gemini evidence, golden tests plus integrity number, user-testing report, git contribution table. |

## How the three layers cooperate
1. Rules and the structural extractor always run, so the app works offline and in demos.
2. If a key is set, Gemini's points are merged in. Anything Gemini skipped is filled from the rule layers, never invented.
3. The verifier runs last over every point. `Evidence integrity violations` in the Evidence Lab and `eval.py` must be 0.

## Likely judge questions
**Q: How do you know the AI did not invent a quote?**
The check is code, not AI. Press **🛡 Verifier test**: an invented quote and a paraphrase are rejected, a genuine one is kept. `check_ai.py` repeats this on a live Gemini answer by injecting an invented quote (the "tamper test").

**Q: Offline mode is just keyword lists, isn't it?**
Partly, and we say so. `semantic.py` adds sentence-structure frames, so "Need a CRM for my dental clinic. Receptionists should be able to reschedule appointments..." finds the project, the features, the hedge ("maybe ... later"), the exclusion ("No inventory tracking") and the capacity ("Handle 500 patients") with no domain word list. Limits: English only, no real grammar parser, can miss unusual phrasing; the user confirms everything.

**Q: Why is the verifier tolerant of punctuation?**
Clients paste from chats with curly quotes and line breaks. Matching is strict first, then punctuation-insensitive, and positions always point at the original text.

**Q: What stops a prompt injection inside the client message?**
The model gets the message as data inside tags with a system prompt that says so; and even a hijacked model cannot confirm anything, because every Confirmed point needs a quote found in the message. `check_ai.py` includes a hostile message.

**Q: Is the sign-off legally binding?**
No. It records a name, a time and a SHA-256 fingerprint of the approved version. It is a simple record of agreement.

**Q: What would break at scale?**
SQLite with one worker, no accounts (cookie only), free hosting wipes data. Said honestly in `DEPLOY.md`.

**Q: Where is the user-testing evidence?**
`USER_TESTING_RESULTS.md`, generated from `testing/sessions.csv` and in-app feedback. If it says "no records", we have not run sessions yet.
