# Architecture and main technical decisions

```
Browser (HTML, CSS, vanilla JS)           Flask server (Python)                  SQLite
 paste · review · edit · approve   ───►   app.py  routes, visitor cookie   ───►  projects, messages,
 client page /c/<token>                   workflow.py  brief, replies,           requirements, evidence,
 sign-off page /a/<token>                              approval, changes,        history, versions, changes,
                                                       sign-off, exports         share_links, approval_links,
                                          extract/                                signoffs, feedback, metrics
                                            rules.py     rule engine (always runs)
                                            ai.py        Gemini (optional)
                                            verifier.py  code that checks every quote
```

## Main decisions
| Decision | Why |
|---|---|
| **The verifier is ordinary code, not AI.** A point can be Confirmed only if its quote is found in the named message. | This is the core promise: no proof, no promise. An AI that invents a quote is caught and downgraded to Unclear. |
| **Rule engine always runs; Gemini is optional and merged in.** | The product works offline and in demos. If Gemini fails, times out or returns bad JSON, the rule engine answers and a notice says so. |
| **The model sees the message as data** (system prompt, fixed JSON schema, temperature 0, one repair retry, backoff on 429/5xx). | Prompt-injection text in a client message is analysed, never obeyed. |
| **Every user edit becomes a "User note".** | An edit is the builder's word, not the client's, so it is never shown as client-confirmed. |
| **Approved versions are immutable snapshots.** Later changes are proposals the user accepts or dismisses. | A ledger both sides can check; nothing changes silently. |
| **Client sign-off records a name, time and a fingerprint (hash) of the approved snapshot.** A new version needs a new agreement. | Proof that the client saw exactly this version. It is a simple record of agreement, not a legal signature. |
| **Visitor cookie + ownership check on every `/api/project/...` route.** | A public deployment must not let one visitor read another's requests. |
| **SQLite, parameterised queries, textContent only in the UI.** | No SQL injection; pasted HTML or scripts stay plain text (tested). |

## Data sources, services and libraries
- Text the user pastes; team-maintained lists in `data/` (vague terms, checklists, samples).
- **Flask**, **gunicorn**, **pytest**, Python standard library (sqlite3, urllib, hashlib).
- **Google Gemini API** (`gemini-2.5-flash`), optional, called from the server so the key stays private.
- No other external services, templates or datasets. Fonts are system fonts.
