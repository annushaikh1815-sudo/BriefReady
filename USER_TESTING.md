# User testing

**Status: not yet run.** No testing session is recorded in this repository. The tables below are filled by
`python evidence_report.py` from real records only, and that script says "no records" while there are none.
Do not copy numbers in from anywhere else: judges can ask each tester's name and what they said.

## Who and how
3 to 5 people who receive project requests: freelancers, students who take project work, small agencies.
10 minutes each. Ask for consent before quoting anyone, and never record names.

## Script
1. Show only the home page. Ask: "What do you think this does?" Write the answer **word for word**.
2. Give them a real or messy request. Ask them to paste it and tell you what is confirmed, unclear and missing
   *before* they click anything else.
3. Ask them to answer one question as a client (open the client link on a phone), then approve, then open the sign-off link.
4. Ask: "What confused you? What would you change? Would you use this for a real client?"
5. Press **🛡 Verifier test** with them and ask: "Do you believe the confirmed points? Why or why not?"

## How to record (two places, both real)
- **By hand:** add one row per session to `testing/sessions.csv` (columns are already there).
- **In the app:** the feedback box at the bottom of a project (rating, useful yes/no, what was missed).
  Free hosting wipes the database on restart, so run `python evidence_report.py` on the same machine **before** you redeploy.

Then run:
```bash
python evidence_report.py      # writes USER_TESTING_RESULTS.md (commit it)
```

## After each session: change something, then record it
The strongest evidence is "tester 2 did X, so we changed Y". Put the change in the `change_we_made` column and in your commit message.

## Results
See `USER_TESTING_RESULTS.md` (generated). If that file says "No user-testing records exist yet", testing has not been done.
