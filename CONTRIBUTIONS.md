# Team contributions

Judges can ask each member to explain their own part, so this must be true and every member must be able to talk through it.
`CODE_TOUR.md` has a plain-language tour of every module and the questions judges are likely to ask.

## 1. Fill this in (names and roles are facts only you know)
| Team member | Role | What I personally built or decided | Files / commits I can explain |
|---|---|---|---|
| (name) | | | |
| (name) | | | |
| (name) | | | |

## 2. Let git prove it
Each member commits with **their own** git name and email (`git config user.name "Your Name"`), then:
```bash
python contributions.py        # writes CONTRIBUTIONS_GENERATED.md from the real commit history
```
Commit that file. If one person made every commit, say so honestly in section 1 and describe how the others contributed (research, testing, design, writing).

## 3. Tools and AI assistance (disclosure)
- AI assistants (Claude) helped plan, write and review code and documents in this project, including the generic extractor
  (`extract/semantic.py`), the Verifier test and AI-status buttons, `check_ai.py`, and the evidence tooling.
  Every member must read and be able to explain the parts they present.
- Libraries: Flask, gunicorn, pytest. Optional service: Google Gemini API.
- No templates or previously written code were reused; list any exception here.
