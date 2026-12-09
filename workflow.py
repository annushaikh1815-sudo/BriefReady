"""Workflow logic: projects, replies, approval, change alerts, versions, client link, evidence.

Rule of the product: a requirement is Confirmed only with a quote that code verified.
A user's own edit becomes a 'User note' and never counts as client-confirmed.
"""
import html
import hashlib
import json
import re
import secrets

import db
from extract import rules, verifier

NOT_SURE_RX = re.compile(r"\b(not sure|don'?t know|dont know|idk|help me decide|you decide|no idea|suggest|unsure)\b", re.I)
FIELD_BY_CATEGORY = [
    ("deliverable", "Project"), ("scope", "Scope (pages / screens)"), ("feature", "Features"),
    ("payment_methods", "Features"), ("design", "Design"), ("deadline", "Deadline"),
    ("budget", "Constraints (budget, platform)"), ("platform", "Constraints (budget, platform)"),
    ("responsibilities", "Responsibilities (content, photos)"), ("definition_of_done", "Definition of done"),
    ("exclusion", "Not included"), ("conflict", "Open risks"), ("risk", "Open risks"),
    ("forgotten", "Often forgotten")]
FIELD_ORDER = ["Project", "Scope (pages / screens)", "Features", "Design", "Deadline", "Constraints (budget, platform)",
               "Responsibilities (content, photos)", "Definition of done", "Not included", "Open risks", "Often forgotten"]
STATE_WORD = {"confirmed": "Confirmed", "unclear": "Unclear", "missing": "Missing", "usernote": "User note", "removed": "Removed"}


# ------------------------------------------------------------------ writing helpers
def _insert_point(c, pid, mid, p, source="rules"):
    cur = c.execute(
        "INSERT INTO requirements(project_id,key,category,label,value,state,blocking,priority,round,question,example,why,how,"
        "quote,quote_start,quote_end,message_id,conflict_quote,conflict_start,conflict_end,verified,note,user_note,source)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (pid, p["key"], p["category"], p.get("label"), p.get("value"), p["state"], 1 if p.get("blocking") else 0,
         p.get("priority", 9), p.get("round", 2), p.get("question"), p.get("example"), p.get("why"), p.get("how"),
         p.get("quote"), p.get("quote_start"), p.get("quote_end"), mid, p.get("conflict_quote"),
         p.get("conflict_start"), p.get("conflict_end"), 1 if p.get("verified") else 0, p.get("note"), 0,
         p.get("source", source)))
    rid = cur.lastrowid
    if p.get("quote"):
        c.execute("INSERT INTO evidence(requirement_id,message_id,quote,start,end,verified,created_at) VALUES(?,?,?,?,?,?,?)",
                  (rid, mid, p["quote"], p.get("quote_start"), p.get("quote_end"), 1 if p.get("verified") else 0, db.now()))
    return rid


def _log(c, pid, rid, old, new_vals, mid, by, prev=None):
    c.execute("INSERT INTO history(project_id,requirement_id,old_value,new_value,old_state,new_state,old_quote,new_quote,"
              "message_id,changed_at,changed_by,prev_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              (pid, rid, old.get("value") if old else None, new_vals.get("value"), old.get("state") if old else None,
               new_vals.get("state"), old.get("quote") if old else None, new_vals.get("quote"), mid, db.now(), by, prev))


def _update_req(c, rid, old, fields, mid, by):
    sets = dict(fields)
    sets["message_id"] = mid
    sets["user_note"] = 0
    cols = ", ".join(f"{k}=?" for k in sets)
    c.execute(f"UPDATE requirements SET {cols} WHERE id=?", list(sets.values()) + [rid])
    if sets.get("quote"):
        c.execute("INSERT INTO evidence(requirement_id,message_id,quote,start,end,verified,created_at) VALUES(?,?,?,?,?,?,?)",
                  (rid, mid, sets["quote"], sets.get("quote_start"), sets.get("quote_end"), sets.get("verified", 0), db.now()))
    _log(c, old["project_id"], rid, old, fields, mid, by)


def _snapshot(c, pid):
    rows = c.execute("SELECT id,key,category,label,value,state,quote FROM requirements WHERE project_id=? AND state!='removed' ORDER BY id", (pid,)).fetchall()
    return json.dumps([dict(r) for r in rows])


# ------------------------------------------------------------------ projects
def create_project(text, result, is_demo=False, analysis_ms=0, owner=None):
    pts = result["points"]
    deliverable = next((p["value"] for p in pts if p["category"] == "deliverable" and p.get("value")), None)
    title = (deliverable or text.strip().split("\n")[0])[:70]
    with db.tx() as c:
        pid = c.execute("INSERT INTO projects(title,project_type,mode,notices_json,is_demo,created_at,analysis_ms,report_json,owner) VALUES(?,?,?,?,?,?,?,?,?)",
                        (title, result["project_type"], result["mode"], json.dumps(result["notices"]), 1 if is_demo else 0,
                         db.now(), analysis_ms, json.dumps(result.get("verification")), owner)).lastrowid
        mid = c.execute("INSERT INTO messages(project_id,type,text,label,received_at) VALUES(?,?,?,?,?)",
                        (pid, "request", text, "Original request", db.now())).lastrowid
        for p in pts:
            _insert_point(c, pid, mid, p, p.get("source", "rules"))
    return pid


def delete_project(pid):
    with db.tx() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM requirements WHERE project_id=?", (pid,)).fetchall()]
        for rid in ids:
            c.execute("DELETE FROM evidence WHERE requirement_id=?", (rid,))
        for t in ("requirements", "history", "versions", "changes", "share_links", "feedback", "metrics", "messages", "approval_links", "signoffs"):
            c.execute(f"DELETE FROM {t} WHERE project_id=?", (pid,))
        c.execute("DELETE FROM projects WHERE id=?", (pid,))


OWN = "(owner=? OR owner IS NULL)"   # NULL = projects made before owners existed (local single-user data)


def owns(pid, owner):
    return bool(db.one("SELECT 1 AS x FROM projects WHERE id=? AND " + OWN, (pid, owner)))


def delete_all(demo_only=False, owner=None):
    where, args = [], []
    if demo_only:
        where.append("is_demo=1")
    if owner is not None:
        where.append(OWN); args.append(owner)
    rows = db.q("SELECT id FROM projects" + (" WHERE " + " AND ".join(where) if where else ""), tuple(args))
    for r in rows:
        delete_project(r["id"])
    return len(rows)


# ------------------------------------------------------------------ editing (user notes)
def edit_requirement(pid, rid, value):
    value = (value or "").strip()
    if not value:
        return {"ok": False, "error": "empty", "message": "Please type something first."}
    if len(value) > 600:
        return {"ok": False, "error": "too_long", "message": "That is a bit long. Please keep it under 600 characters."}
    with db.tx() as c:
        r = c.execute("SELECT * FROM requirements WHERE id=? AND project_id=?", (rid, pid)).fetchone()
        if not r or r["state"] == "removed":
            return {"ok": False, "error": "not_found", "message": "That point no longer exists."}
        old = dict(r)
        prev = json.dumps(old)
        c.execute("UPDATE requirements SET value=?, state='usernote', user_note=1, source='user', note=? WHERE id=?",
                  (value, "User note: not confirmed by the client", rid))
        _log(c, pid, rid, old, {"value": value, "state": "usernote", "quote": None}, None, "user", prev)
    return {"ok": True}


def undo_edit(pid, hist_id):
    with db.tx() as c:
        h = c.execute("SELECT * FROM history WHERE id=? AND project_id=? AND changed_by='user' AND undone=0", (hist_id, pid)).fetchone()
        if not h:
            return {"ok": False, "error": "nothing_to_undo", "message": "There is nothing to undo."}
        latest = c.execute("SELECT MAX(id) FROM history WHERE requirement_id=? AND undone=0", (h["requirement_id"],)).fetchone()[0]
        if latest != h["id"]:
            return {"ok": False, "error": "stale", "message": "That change has already been built on, so it cannot be undone."}
        prev = json.loads(h["prev_json"])
        keep = ["value", "state", "user_note", "source", "note", "quote", "quote_start", "quote_end", "verified", "message_id"]
        c.execute("UPDATE requirements SET " + ", ".join(f"{k}=?" for k in keep) + " WHERE id=?",
                  [prev.get(k) for k in keep] + [h["requirement_id"]])
        c.execute("UPDATE history SET undone=1 WHERE id=?", (hist_id,))
    return {"ok": True}


# ------------------------------------------------------------------ replies
def _same(a, b):
    return (a or "").strip().lower() == (b or "").strip().lower()


def apply_reply(pid, text, result, label="Client reply"):
    diff = {"resolved": [], "updated": [], "new": [], "still_open": 0}
    with db.tx() as c:
        mid = c.execute("INSERT INTO messages(project_id,type,text,label,received_at) VALUES(?,?,?,?,?)",
                        (pid, "reply", text, label, db.now())).lastrowid
        reqs = {r["key"]: dict(r) for r in c.execute("SELECT * FROM requirements WHERE project_id=? AND state!='removed'", (pid,)).fetchall()}
        for p in result["points"]:
            if not p.get("verified"):
                continue
            fields = {"value": p.get("value"), "state": p["state"], "quote": p.get("quote"), "quote_start": p.get("quote_start"),
                      "quote_end": p.get("quote_end"), "verified": 1, "source": p.get("source", "rules"),
                      "note": None, "how": p.get("how")}
            existing = reqs.get(p["key"])
            if p["category"] == "exclusion":
                fk = "feature:" + p["key"].split(":", 1)[1]
                if fk in reqs:
                    _update_req(c, reqs[fk]["id"], reqs[fk], {"state": "removed", "value": reqs[fk]["value"], "quote": p["quote"]}, mid, "client")
                    diff["updated"].append({"label": reqs[fk]["label"], "old": reqs[fk]["value"], "new": "Not needed", "quote": p["quote"]})
                if existing is None:
                    _insert_point(c, pid, mid, p)
                    diff["new"].append({"label": p["label"], "new": p["value"], "quote": p["quote"]})
                continue
            if p["state"] == "confirmed":
                if existing is None:
                    _insert_point(c, pid, mid, p)
                    diff["new"].append({"label": p["label"], "new": p["value"], "quote": p["quote"]})
                elif existing["state"] != "confirmed" or not _same(existing["value"], p["value"]):
                    old_disp = existing["value"] or existing["quote"] or "(missing)"
                    bucket = "resolved" if existing["state"] != "confirmed" else "updated"
                    _update_req(c, existing["id"], existing, fields, mid, "client")
                    diff[bucket].append({"label": existing["label"], "old": old_disp, "new": p["value"], "quote": p["quote"]})
            elif p["state"] == "unclear" and existing and (existing["state"] == "missing" or (
                    existing["state"] == "unclear" and (existing["quote"] or "").strip().lower() != (p["quote"] or "").strip().lower())):
                _update_req(c, existing["id"], existing, fields, mid, "client")
                diff["updated"].append({"label": existing["label"], "old": existing["quote"] or "(missing)", "new": "Unclear: " + (p["quote"] or ""), "quote": p["quote"]})
        c.execute("UPDATE messages SET diff_json=? WHERE id=?", (json.dumps(diff), mid))
        left = c.execute("SELECT COUNT(*) FROM requirements WHERE project_id=? AND blocking=1 AND state!='confirmed' AND state!='removed'", (pid,)).fetchone()[0]
        diff["still_open"] = left
        c.execute("UPDATE messages SET diff_json=? WHERE id=?", (json.dumps(diff), mid))
    return {"ok": True, "diff": diff, "message_id": mid}


def apply_answers(pid, answers):
    """Answers from the client link: {requirement_id: text}. The answer is the client's own wording."""
    diff = {"resolved": [], "updated": [], "new": [], "still_open": 0}
    parts, plan = [], []
    pos = 0
    with db.tx() as c:
        rows = {r["id"]: dict(r) for r in c.execute("SELECT * FROM requirements WHERE project_id=? AND state!='removed'", (pid,)).fetchall()}
    for rid_s, ans in answers.items():
        try:
            rid = int(rid_s)
        except ValueError:
            continue
        ans = (ans or "").strip()[:600]
        r = rows.get(rid)
        if not ans or not r or NOT_SURE_RX.search(ans):
            continue
        qtext = (r["question"] or r["label"] or "Question")
        block = qtext + "\n" + ans
        start = pos + len(qtext) + 1
        parts.append(block)
        plan.append((r, ans, start, start + len(ans)))
        pos += len(block) + 2
    if not plan:
        return {"ok": False, "error": "no_answers", "message": "Please answer at least one question."}
    text = "\n\n".join(parts)
    with db.tx() as c:
        mid = c.execute("INSERT INTO messages(project_id,type,text,label,received_at) VALUES(?,?,?,?,?)",
                        (pid, "reply", text, "Client answers (link)", db.now())).lastrowid
        for r, ans, s, e in plan:
            span = verifier.verify_quote(ans, text, (s, e))
            if not span:
                continue
            state, value = "confirmed", ans
            cat = r["category"]
            if cat == "deadline":
                m = rules.DEADLINE_RX.search(ans) or rules.DATE_ONLY_RX.search(ans)
                if m:
                    value = m.group("date").strip()
                else:
                    state, value = "unclear", None
            elif cat == "design" and rules.DESIGN_RX.fullmatch(ans.strip(" .!")):
                state, value = "unclear", None
            elif cat == "budget" and rules.BUDGET_VAGUE_RX.fullmatch(ans.strip(" .!")):
                state, value = "unclear", None
            elif cat == "payment_methods":
                ms = [m.group(0).strip() for m in rules.METHOD_RX.finditer(ans)]
                value = ", ".join(dict.fromkeys(ms)) if ms else ans
            fields = {"value": value, "state": state, "quote": ans, "quote_start": span[0], "quote_end": span[1],
                      "verified": 1, "source": "client", "note": None, "how": "Client answered this question on the review link"}
            bucket = "resolved" if state == "confirmed" and r["state"] != "confirmed" else "updated"
            _update_req(c, r["id"], r, fields, mid, "client")
            diff[bucket].append({"label": r["label"], "old": r["value"] or r["quote"] or "(missing)", "new": value or ans, "quote": ans})
        left = c.execute("SELECT COUNT(*) FROM requirements WHERE project_id=? AND blocking=1 AND state!='confirmed' AND state!='removed'", (pid,)).fetchone()[0]
        diff["still_open"] = left
        c.execute("UPDATE messages SET diff_json=? WHERE id=?", (json.dumps(diff), mid))
    return {"ok": True, "diff": diff, "message_id": mid}


# ------------------------------------------------------------------ approval and change alerts
def _blockers(active):
    return [r for r in active if r["blocking"] and r["state"] != "confirmed"]


def approve(pid, force=False):
    proj = db.one("SELECT * FROM projects WHERE id=?", (pid,))
    if not proj:
        return {"ok": False, "error": "not_found", "message": "Project not found."}
    if proj["current_version"] > 0:
        return {"ok": False, "error": "already", "message": "This brief is already approved."}
    active = db.q("SELECT * FROM requirements WHERE project_id=? AND state!='removed' ORDER BY id", (pid,))
    blockers = _blockers(active)
    if blockers and not force:
        return {"ok": False, "error": "not_ready", "message": "Some important items are still open.",
                "blockers": [{"label": b["label"], "state": STATE_WORD[b["state"]]} for b in blockers]}
    with db.tx() as c:
        c.execute("UPDATE projects SET approved_at=?, current_version=1 WHERE id=?", (db.now(), pid))
        c.execute("INSERT INTO versions(project_id,number,approved_at,snapshot_json,reason) VALUES(?,?,?,?,?)",
                  (pid, 1, db.now(), _snapshot(c, pid), "Approved" + (" with open items" if blockers else "")))
        c.execute("UPDATE share_links SET revoked=1 WHERE project_id=?", (pid,))
    return {"ok": True, "version": 1, "open_items": len(blockers)}


def propose_changes(pid, text):
    proj = db.one("SELECT * FROM projects WHERE id=?", (pid,))
    if not proj or proj["current_version"] < 1:
        return {"ok": False, "error": "not_approved", "message": "Approve the brief first. Until then, use the reply box."}
    text = rules.normalize_text(text)
    current = db.q("SELECT * FROM requirements WHERE project_id=? AND state!='removed'", (pid,))
    props = rules.detect_changes(text, current)
    made = []
    with db.tx() as c:
        mid = c.execute("INSERT INTO messages(project_id,type,text,label,received_at) VALUES(?,?,?,?,?)",
                        (pid, "change", text, "Message after approval", db.now())).lastrowid
        pend = {(r["kind"], r["key"]) for r in c.execute("SELECT kind,key FROM changes WHERE project_id=? AND status='pending'", (pid,)).fetchall()}
        for p in props:
            span = verifier.verify_quote(p["quote"], text, (p["start"], p["end"]))
            if not span or (p["kind"], p["key"]) in pend:
                continue
            cid = c.execute("INSERT INTO changes(project_id,message_id,kind,key,label,old_value,new_value,quote,quote_start,quote_end,status,created_at)"
                            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (pid, mid, p["kind"], p["key"], p["label"], p["old_value"], p["new_value"], p["quote"], span[0], span[1], "pending", db.now())).lastrowid
            made.append(cid)
    return {"ok": True, "count": len(made), "message_id": mid}


def accept_change(pid, cid):
    with db.tx() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=? AND project_id=? AND status='pending'", (cid, pid)).fetchone()
        if not ch:
            return {"ok": False, "error": "not_found", "message": "That change was already handled."}
        ch = dict(ch)
        mid = ch["message_id"]
        proj = dict(c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())
        rid = None
        if ch["kind"] == "ADDED":
            old = c.execute("SELECT * FROM requirements WHERE project_id=? AND key=?", (pid, ch["key"])).fetchone()
            fields = {"value": ch["new_value"], "state": "confirmed", "quote": ch["quote"], "quote_start": ch["quote_start"],
                      "quote_end": ch["quote_end"], "verified": 1, "source": "client", "note": None,
                      "how": "Client asked for this after approval"}
            if old:
                rid = old["id"]
                _update_req(c, rid, dict(old), fields, mid, "client")
            else:
                p = dict(fields, key=ch["key"], category="feature", label=ch["label"], blocking=False, priority=7, round=2)
                rid = _insert_point(c, pid, mid, p, "client")
                _log(c, pid, rid, None, fields, mid, "client")
        else:
            old = c.execute("SELECT * FROM requirements WHERE project_id=? AND key=? AND state!='removed'", (pid, ch["key"])).fetchone()
            if old:
                rid = old["id"]
                if ch["kind"] == "REMOVED":
                    _update_req(c, rid, dict(old), {"value": old["value"], "state": "removed", "quote": ch["quote"],
                                                    "quote_start": ch["quote_start"], "quote_end": ch["quote_end"], "verified": 1}, mid, "client")
                else:
                    _update_req(c, rid, dict(old), {"value": ch["new_value"], "state": "confirmed", "quote": ch["quote"],
                                                    "quote_start": ch["quote_start"], "quote_end": ch["quote_end"], "verified": 1,
                                                    "source": "client", "note": None}, mid, "client")
        c.execute("UPDATE changes SET status='accepted', requirement_id=? WHERE id=?", (rid, cid))
        n = proj["current_version"] + 1
        c.execute("UPDATE projects SET current_version=? WHERE id=?", (n, pid))
        c.execute("INSERT INTO versions(project_id,number,approved_at,snapshot_json,reason) VALUES(?,?,?,?,?)",
                  (pid, n, db.now(), _snapshot(c, pid), f"{ch['kind'].title()}: {ch['label']}"))
    return {"ok": True, "version": n}


def dismiss_change(pid, cid):
    n = db.one("SELECT COUNT(*) AS n FROM changes WHERE id=? AND project_id=? AND status='pending'", (cid, pid))["n"]
    if not n:
        return {"ok": False, "error": "not_found", "message": "That change was already handled."}
    db.ex("UPDATE changes SET status='dismissed' WHERE id=?", (cid,))
    return {"ok": True}


# ------------------------------------------------------------------ share link
def create_share(pid):
    proj = db.one("SELECT * FROM projects WHERE id=?", (pid,))
    if not proj or proj["current_version"] > 0:
        return {"ok": False, "error": "closed", "message": "The client link is available before approval. After approval, use change alerts."}
    row = db.one("SELECT token FROM share_links WHERE project_id=? AND revoked=0", (pid,))
    if row:
        return {"ok": True, "token": row["token"]}
    token = secrets.token_urlsafe(16)
    db.ex("INSERT INTO share_links(token,project_id,created_at) VALUES(?,?,?)", (token, pid, db.now()))
    return {"ok": True, "token": token}


def revoke_share(pid):
    db.ex("UPDATE share_links SET revoked=1 WHERE project_id=?", (pid,))
    return {"ok": True}


def client_view(token):
    link = db.one("SELECT * FROM share_links WHERE token=?", (token,))
    if not link or link["revoked"]:
        return None
    st = get_state(link["project_id"])
    sugg = rules.CHECK["suggestions"]

    def item(q):
        return {"req_id": q["req_id"], "question": q["question"], "example": q.get("example"),
                "category": q["category"], "suggestions": sugg.get(q["category"], sugg["default"])}
    return {"title": st["title"], "first_round": [item(q) for q in st["questions"]["first_round"]],
            "second_round": [item(q) for q in st["questions"]["second_round"][:6]]}


# ------------------------------------------------------------------ client sign-off (proof of agreement)
def create_signoff_link(pid):
    proj = db.one("SELECT current_version FROM projects WHERE id=?", (pid,))
    if not proj or proj["current_version"] < 1:
        return {"ok": False, "error": "not_approved", "message": "Approve the brief first, then ask the client to sign off."}
    row = db.one("SELECT token FROM approval_links WHERE project_id=? AND revoked=0", (pid,))
    if row:
        return {"ok": True, "token": row["token"]}
    token = secrets.token_urlsafe(16)
    db.ex("INSERT INTO approval_links(token,project_id,created_at) VALUES(?,?,?)", (token, pid, db.now()))
    return {"ok": True, "token": token}


def revoke_signoff(pid):
    db.ex("UPDATE approval_links SET revoked=1 WHERE project_id=?", (pid,))
    return {"ok": True}


def _agreements(pid):
    return db.q("SELECT version,name,agreed_at FROM signoffs WHERE project_id=? ORDER BY id", (pid,))


def signoff_state(pid, version):
    link = db.one("SELECT token FROM approval_links WHERE project_id=? AND revoked=0", (pid,))
    allr = _agreements(pid)
    cur = [a for a in allr if a["version"] == version]
    return {"token": link["token"] if link else None, "version": version, "current": cur,
            "older": [a for a in allr if a["version"] != version], "agreed_current": bool(cur)}


def signoff_view(token):
    link = db.one("SELECT * FROM approval_links WHERE token=?", (token,))
    if not link or link["revoked"]:
        return None
    pid = link["project_id"]
    proj = db.one("SELECT title,current_version FROM projects WHERE id=?", (pid,))
    if not proj:
        return None
    ver = db.one("SELECT snapshot_json,approved_at FROM versions WHERE project_id=? AND number=?", (pid, proj["current_version"]))
    snap = json.loads(ver["snapshot_json"]) if ver else []
    agreed = [{"label": r["label"], "value": r["value"], "quote": r["quote"]} for r in snap
              if r["state"] == "confirmed" and r["category"] not in ("exclusion", "forgotten", "risk", "conflict")]
    excluded = [r["value"] or r["label"] for r in snap if r["state"] == "confirmed" and r["category"] == "exclusion"]
    open_items = [r["label"] for r in snap if r["state"] in ("unclear", "missing") and r["category"] in rules.BLOCKING]
    st = signoff_state(pid, proj["current_version"])
    return {"title": proj["title"], "version": proj["current_version"], "approved_at": ver["approved_at"] if ver else None,
            "agreed": agreed, "excluded": excluded, "open_items": open_items, "agreements": st["current"]}


def agree_signoff(token, name):
    link = db.one("SELECT * FROM approval_links WHERE token=?", (token,))
    if not link or link["revoked"]:
        return {"ok": False, "error": "revoked", "message": "This link is no longer active."}
    name = re.sub(r"\s+", " ", (name or "")).strip()
    if len(name) < 2 or len(name) > 80:
        return {"ok": False, "error": "bad_name", "message": "Please type your full name (2 to 80 letters)."}
    pid = link["project_id"]
    proj = db.one("SELECT current_version FROM projects WHERE id=?", (pid,))
    ver = db.one("SELECT snapshot_json FROM versions WHERE project_id=? AND number=?", (pid, proj["current_version"]))
    if not ver:
        return {"ok": False, "error": "not_approved", "message": "This brief is not approved yet."}
    if any(a["name"].lower() == name.lower() and a["version"] == proj["current_version"] for a in _agreements(pid)):
        return {"ok": True, "already": True, "version": proj["current_version"]}
    fp = hashlib.sha256(ver["snapshot_json"].encode("utf-8")).hexdigest()[:16]
    db.ex("INSERT INTO signoffs(project_id,version,name,agreed_at,fingerprint) VALUES(?,?,?,?,?)",
          (pid, proj["current_version"], name, db.now(), fp))
    return {"ok": True, "version": proj["current_version"], "fingerprint": fp}


# ------------------------------------------------------------------ state for the UI
def _bool(r):
    r = dict(r)
    r["blocking"] = bool(r["blocking"])
    r["verified"] = bool(r["verified"])
    r["user_note"] = bool(r["user_note"])
    return r


def _display(r):
    st = r["state"]
    if st == "confirmed":
        return r["value"] or r["quote"] or ""
    if st == "usernote":
        return f"{r['value']} (User note: not yet confirmed by the client)"
    if r.get("quote"):
        return f'"{r["quote"]}"; To be confirmed'
    return "To be confirmed"


def build_questions(active):
    open_ = [r for r in active if r["state"] in ("unclear", "missing", "usernote") and r["question"]]
    open_.sort(key=lambda r: (r["priority"], r["id"]))
    items = []
    for r in open_:
        items.append({"req_id": r["id"], "category": r["category"], "label": r["label"], "question": r["question"],
                      "example": r["example"], "why": r["why"] or "", "quote": r["quote"], "state": r["state"],
                      "round": r["round"], "priority": r["priority"]})
    first = [i for i in items if i["round"] == 1][:6]
    ids = {i["req_id"] for i in first}
    return {"first_round": first, "second_round": [i for i in items if i["req_id"] not in ids]}


def questions_text(items):
    if not items:
        return ""
    lines = ["Hi! To get your project started, could you help me with these quick questions?", ""]
    for n, i in enumerate(items, 1):
        lines.append(f"{n}. {i['question']}")
        if i.get("example"):
            lines.append(f"   ({i['example']})")
    lines += ["", "Thank you!"]
    return "\n".join(lines)


def build_brief(active):
    groups = {}
    for cat, field in FIELD_BY_CATEGORY:
        for r in active:
            if r["category"] == cat:
                groups.setdefault(field, []).append(
                    {"req_id": r["id"], "label": r["label"], "text": _display(r), "state": r["state"], "category": cat,
                     "quote": r["quote"]})
    return [{"field": f, "items": groups[f]} for f in FIELD_ORDER if f in groups]


def brief_text(title, brief, version=None):
    out = [f"PROJECT BRIEF: {title}" + (f" (Version {version})" if version else ""), ""]
    for g in brief:
        out.append(g["field"].upper())
        for i in g["items"]:
            flag = "" if i["state"] == "confirmed" else f" [{STATE_WORD[i['state']]}]"
            if g["field"] in ("Features", "Often forgotten", "Open risks", "Not included"):
                out.append(f"- {i['label']}: {i['text']}{flag}" if i["state"] != "confirmed" or i["label"].lower() not in i["text"].lower() else f"- {i['text']}")
            else:
                out.append(f"- {i['text']}{flag}")
        out.append("")
    return "\n".join(out).strip()


def build_checklist(active):
    items, pending = [], []
    methods_open = not any(r["category"] == "payment_methods" and r["state"] == "confirmed" for r in active)
    for r in active:
        if r["category"] == "deliverable" and r["state"] == "confirmed":
            items.append({"text": r["value"], "state": "confirmed"})
        elif r["category"] == "feature" and r["state"] == "confirmed":
            extra = "; method To be confirmed" if r["key"] == "feature:payments" and methods_open else ""
            items.append({"text": r["value"] + (f" (confirmed{extra})" if extra else ""), "state": "confirmed"})
        elif r["category"] == "exclusion":
            items.append({"text": f"Not included: {r['value']}", "state": "excluded"})
        elif r["category"] in ("scope", "deadline", "design", "responsibilities", "definition_of_done") and r["state"] != "confirmed":
            pending.append(r["label"].lower())
    if pending:
        items.append({"text": ", ".join(pending[:-1]) + (" and " if len(pending) > 1 else "") + pending[-1] + ": To be confirmed", "state": "missing"})
    return items


def checklist_text(items):
    return "\n".join(("[ ] " + i["text"]) if i["state"] != "excluded" else ("[x] " + i["text"]) for i in items)


def get_state(pid):
    proj = db.one("SELECT * FROM projects WHERE id=?", (pid,))
    if not proj:
        return None
    msgs = db.q("SELECT id,type,text,label,received_at,diff_json FROM messages WHERE project_id=? ORDER BY id", (pid,))
    for m in msgs:
        m["diff"] = json.loads(m.pop("diff_json") or "null")
    reqs = [_bool(r) for r in db.q("SELECT * FROM requirements WHERE project_id=? ORDER BY id", (pid,))]
    active = [r for r in reqs if r["state"] != "removed"]
    hist = db.q("SELECT id,requirement_id,old_value,new_value,old_state,new_state,old_quote,new_quote,message_id,changed_at,changed_by,undone FROM history WHERE project_id=? AND undone=0 ORDER BY id", (pid,))
    labels = {r["id"]: r["label"] for r in reqs}
    for h in hist:
        h["label"] = labels.get(h["requirement_id"], "")
    versions = db.q("SELECT number,approved_at,snapshot_json,reason FROM versions WHERE project_id=? ORDER BY number", (pid,))
    for v in versions:
        v["snapshot"] = json.loads(v.pop("snapshot_json"))
    changes = db.q("SELECT * FROM changes WHERE project_id=? ORDER BY id", (pid,))

    # readiness
    blockers = _blockers(active)
    total = sum(1 for r in active if r["blocking"])
    readiness = {"ready": total > 0 and not blockers, "total": total, "resolved": total - len(blockers),
                 "blockers": [{"req_id": b["id"], "label": b["label"], "state": b["state"], "category": b["category"]} for b in blockers]}
    questions = build_questions(active)
    brief = build_brief(active)
    checklist = build_checklist(active)
    approved = proj["current_version"] > 0

    # evidence
    confirmed = [r for r in active if r["state"] == "confirmed"]
    verified_n = sum(1 for r in confirmed if r["verified"])
    downgraded = sum(1 for r in active if r["note"] == "Quote could not be verified")
    evidence = {"confirmed": len(confirmed), "verified": verified_n, "downgraded": downgraded,
                "integrity_violations": len(confirmed) - verified_n}

    # scope meter
    accepted = [c for c in changes if c["status"] == "accepted"]
    pending = [c for c in changes if c["status"] == "pending"]
    v1 = next((v for v in versions if v["number"] == 1), None)
    base = sum(1 for s in v1["snapshot"] if s["category"] == "feature" and s["state"] == "confirmed") if v1 else 0
    added = sum(1 for c in accepted if c["kind"] == "ADDED")
    removed = sum(1 for c in accepted if c["kind"] == "REMOVED")
    changed = sum(1 for c in accepted if c["kind"] == "CHANGED")
    scope = {"base_features": base, "added": added, "removed": removed, "changed": changed, "pending": len(pending),
             "net_percent": round((added - removed) / base * 100) if base else None}

    signoff = signoff_state(pid, proj["current_version"])
    # coach
    replies = [m for m in msgs if m["type"] == "reply"]
    if pending:
        coach = {"text": f"Review {len(pending)} new change{'s' if len(pending) != 1 else ''} from the client.", "tab": "reply", "button": "Review changes"}
    elif approved and not signoff["agreed_current"]:
        coach = {"text": f"Version {proj['current_version']} is locked. Ask the client to sign off, or paste a new message to check for changes.", "tab": "review", "button": "Get sign-off"}
    elif approved:
        coach = {"text": "Client agreed. Paste any new client message to check it for scope changes.", "tab": "reply", "button": "Paste a message"}
    elif readiness["ready"]:
        coach = {"text": "Everything important is confirmed. Approve the brief to lock Version 1.", "tab": "brief", "button": "Go to approve"}
    elif not replies:
        n = len(questions["first_round"])
        coach = {"text": f"Send these {n} question{'s' if n != 1 else ''} to the client.", "tab": "questions", "button": "Open questions"}
    else:
        coach = {"text": f"{len(blockers)} important item{'s are' if len(blockers) != 1 else ' is'} still open. Send the remaining questions or paste the next reply.",
                 "tab": "questions", "button": "Open questions"}

    open_count = len(questions["first_round"]) + len(questions["second_round"])
    health = {"clarity": f"{readiness['resolved']} of {readiness['total']}", "verified": f"{verified_n} of {len(confirmed)}",
              "open_questions": open_count, "blockers": len(blockers), "changes": len(accepted)}
    return {
        "id": proj["id"], "title": proj["title"], "project_type": proj["project_type"],
        "type_label": rules.CHECK.get(proj["project_type"], rules.CHECK["general"])["label"],
        "mode": proj["mode"], "notices": json.loads(proj["notices_json"] or "[]"), "is_demo": bool(proj["is_demo"]),
        "messages": msgs, "points": reqs, "readiness": readiness, "evidence": evidence, "questions": questions,
        "questions_text": questions_text(questions["first_round"]), "brief": brief,
        "brief_text": brief_text(proj["title"], brief, proj["current_version"] or None),
        "checklist": checklist, "checklist_text": checklist_text(checklist), "history": hist,
        "approved": approved, "approved_at": proj["approved_at"], "current_version": proj["current_version"],
        "versions": versions, "changes": changes, "scope": scope, "coach": coach, "health": health,
        "signoff": signoff,
        "share": (db.one("SELECT token FROM share_links WHERE project_id=? AND revoked=0", (pid,)) or {}).get("token"),
    }


# ------------------------------------------------------------------ test the verifier (demo helper)
def test_verifier(pid):
    st = get_state(pid)
    if not st:
        return None
    src = next((m["text"] for m in st["messages"] if m["type"] == "request"), "")
    fake = {"category": "feature", "value": "Free lifetime maintenance", "state": "confirmed",
            "quote": "the client agreed to free lifetime maintenance", "quote_start": None, "quote_end": None}
    real = next((p for p in st["points"] if p["state"] == "confirmed" and p["quote"]), None)
    before = dict(fake)
    verifier.apply_verification(fake, src)
    out = {"fake_quote": before["quote"], "claimed_state": "confirmed", "result_state": fake["state"], "note": fake.get("note"), "verified": fake["verified"]}
    if real:
        out["real_quote"] = real["quote"]
        out["real_verified"] = verifier.verify_quote(real["quote"], src, (real["quote_start"], real["quote_end"])) is not None
    return out


def verifier_demo(text=None):
    """Pass test #1, usable with no project: pretend an AI invented quotes, then let the code check them.

    Three claims are checked against the real message: an invented quote, a paraphrase (right idea, wrong
    words) and a genuine quote. Only the genuine one may stay Confirmed.
    """
    from extract import analyze
    src = (text or "").strip() or load_default_sample()
    real_pt = None
    for p in analyze(src, "request", use_ai=False)["points"]:
        if p["state"] == "confirmed" and p.get("quote") and p["category"] != "forgotten":
            real_pt = p
            break
    claims = [
        {"label": "Invented quote", "category": "feature", "value": "Free lifetime maintenance",
         "quote": "the client agreed to free lifetime maintenance"},
        {"label": "Paraphrase (right idea, not the client's words)", "category": "deadline", "value": "Delivery in two weeks",
         "quote": "please deliver this within a fortnight"},
    ]
    if real_pt:
        claims.append({"label": "Genuine quote", "category": real_pt["category"], "value": real_pt.get("value") or real_pt["label"],
                       "quote": real_pt["quote"]})
    results = []
    for c in claims:
        pt = {"category": c["category"], "value": c["value"], "state": "confirmed", "quote": c["quote"],
              "quote_start": None, "quote_end": None}
        verifier.apply_verification(pt, src)
        results.append({"label": c["label"], "claimed": "confirmed", "quote": c["quote"], "value": c["value"],
                        "result": pt["state"], "verified": pt["verified"], "start": pt["quote_start"], "end": pt["quote_end"],
                        "note": pt.get("note")})
    passed = all((r["result"] == "confirmed") == r["verified"] for r in results) and \
        all(r["result"] != "confirmed" for r in results if r["label"] != "Genuine quote")
    return {"source": src, "results": results, "passed": bool(passed)}


def load_default_sample():
    from extract import load_samples
    return load_samples()["samples"][0]["text"]


# ------------------------------------------------------------------ feedback, metrics, evidence lab
def add_feedback(pid, rating, useful, missed, role, quote_ok):
    rating = max(1, min(5, int(rating)))
    db.ex("INSERT INTO feedback(project_id,rating,useful,missed,role,quote_ok,created_at) VALUES(?,?,?,?,?,?,?)",
          (pid, rating, 1 if useful else 0, (missed or "")[:1000], (role or "other")[:30], 1 if quote_ok else 0, db.now()))
    return {"ok": True}


def add_metric(pid, event, value):
    if event not in ("seconds_to_action", "copy_questions", "copy_brief", "copy_checklist", "client_link", "export"):
        return {"ok": False}
    db.ex("INSERT INTO metrics(project_id,event,value,created_at) VALUES(?,?,?,?)", (pid, event, float(value or 0), db.now()))
    return {"ok": True}


def evidence_summary(owner=None):
    ids = [r["id"] for r in db.q("SELECT id FROM projects WHERE " + OWN, (owner,))] if owner is not None else \
          [r["id"] for r in db.q("SELECT id FROM projects")]
    mine = "(" + ",".join(str(int(i)) for i in ids) + ")" if ids else "(-1)"
    real = f"p.is_demo=0 AND p.mode!='sample' AND p.id IN {mine}"
    nproj = db.one("SELECT COUNT(*) n FROM projects p WHERE " + real)["n"]
    nsample = db.one(f"SELECT COUNT(*) n FROM projects p WHERE p.is_demo=0 AND p.mode='sample' AND p.id IN {mine}")["n"]
    ndemo = db.one(f"SELECT COUNT(*) n FROM projects p WHERE p.is_demo=1 AND p.id IN {mine}")["n"]
    fb = db.q(f"SELECT f.*, p.mode, p.is_demo FROM feedback f JOIN projects p ON p.id=f.project_id WHERE p.is_demo=0 AND p.id IN {mine} ORDER BY f.id DESC")
    ratings = [f["rating"] for f in fb]
    roles = {}
    for f in fb:
        roles[f["role"]] = roles.get(f["role"], 0) + 1
    quotes = [{"text": f["missed"], "role": f["role"], "rating": f["rating"]} for f in fb if f["quote_ok"] and f["missed"]]
    secs = [m["value"] for m in db.q(f"SELECT m.value FROM metrics m JOIN projects p ON p.id=m.project_id WHERE m.event='seconds_to_action' AND p.is_demo=0 AND p.id IN {mine}")]
    ams = [p["analysis_ms"] for p in db.q("SELECT analysis_ms FROM projects p WHERE " + real)]

    def cnt(ev):
        return db.one(f"SELECT COUNT(*) n FROM metrics m JOIN projects p ON p.id=m.project_id WHERE m.event=? AND p.is_demo=0 AND p.id IN {mine}", (ev,))["n"]
    edited = db.one(f"SELECT COUNT(*) n FROM history h JOIN projects p ON p.id=h.project_id WHERE h.changed_by='user' AND p.is_demo=0 AND p.id IN {mine}")["n"]
    rejected = db.one(f"SELECT COUNT(*) n FROM requirements r JOIN projects p ON p.id=r.project_id WHERE r.note='Quote could not be verified' AND p.is_demo=0 AND p.id IN {mine}")["n"]
    unverified = db.one(f"SELECT COUNT(*) n FROM requirements r JOIN projects p ON p.id=r.project_id WHERE r.state='confirmed' AND r.verified=0 AND p.id IN {mine}")["n"]
    return {
        "projects_real": nproj, "projects_sample": nsample, "projects_demo": ndemo,
        "feedback_count": len(fb), "avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "useful_yes": sum(1 for f in fb if f["useful"]), "roles": roles, "quotes": quotes,
        "median_seconds_to_action": sorted(secs)[len(secs) // 2] if secs else None, "seconds_samples": len(secs),
        "avg_analysis_ms": round(sum(ams) / len(ams)) if ams else None,
        "questions_copied": cnt("copy_questions"), "briefs_copied": cnt("copy_brief"), "points_edited": edited,
        "quotes_rejected": rejected, "evidence_integrity_violations": unverified,
    }


def evidence_markdown(s):
    if not s["feedback_count"] and not s["projects_real"]:
        return "# BriefReady evidence summary\n\nNo data yet. Nothing here has been recorded.\n"
    lines = ["# BriefReady evidence summary", "", "Only values actually recorded by this app are listed.", "",
             f"- Real requests analysed (not samples/demo): {s['projects_real']}",
             f"- Sample requests tried: {s['projects_sample']}",
             f"- Feedback responses: {s['feedback_count']}",
             f"- Average rating (1-5): {s['avg_rating'] if s['avg_rating'] is not None else 'n/a'}",
             f"- Said the brief was useful: {s['useful_yes']} of {s['feedback_count']}",
             f"- Median seconds from result to first copy/approve: {s['median_seconds_to_action'] if s['median_seconds_to_action'] is not None else 'n/a'} (n={s['seconds_samples']})",
             f"- Questions copied: {s['questions_copied']}; briefs copied: {s['briefs_copied']}; points edited by users: {s['points_edited']}",
             f"- Quotes rejected by the verifier: {s['quotes_rejected']}",
             f"- Evidence integrity violations (confirmed without a verified quote): {s['evidence_integrity_violations']}", ""]
    if s["roles"]:
        lines.append("Roles: " + ", ".join(f"{k}: {v}" for k, v in s["roles"].items()))
        lines.append("")
    if s["quotes"]:
        lines.append("## Tester quotes (permission given)")
        for q in s["quotes"]:
            lines.append(f'- "{q["text"]}" ({q["role"]}, rated {q["rating"]}/5)')
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ exports
def export_markdown(st):
    lines = [brief_text(st["title"], st["brief"], st["current_version"] or None), "", "CHECKLIST", st["checklist_text"], "",
             "QUESTIONS FOR THE CLIENT", st["questions_text"] or "(none open)", "", "---", "VERIFICATION APPENDIX",
             f"Evidence check: {st['evidence']['verified']} of {st['evidence']['confirmed']} confirmed points have a verified quote; "
             f"{st['evidence']['downgraded']} downgraded. Quote checking proves the wording exists, not that it was understood.", ""]
    src = {m["id"]: m for m in st["messages"]}
    for p in st["points"]:
        if p["state"] == "confirmed" and p["quote"]:
            lines.append(f'- {p["label"]}: "{p["quote"]}" (message: {src.get(p["message_id"], {}).get("label", "?")}, characters {p["quote_start"]}-{p["quote_end"]})')
    so = st.get("signoff") or {}
    if so.get("current") or so.get("older"):
        lines += ["", "CLIENT AGREEMENT"]
        for a in (so.get("older") or []) + (so.get("current") or []):
            lines.append(f"- {a['name']} agreed to Version {a['version']} on {a['agreed_at']}")
    if st["versions"]:
        lines += ["", "VERSIONS"]
        for v in st["versions"]:
            lines.append(f"- Version {v['number']}: {v['approved_at']} ({v['reason']})")
    return "\n".join(lines) + "\n"


def export_html(st):
    e = html.escape
    rows = []
    for g in st["brief"]:
        rows.append(f"<h3>{e(g['field'])}</h3><ul>")
        for i in g["items"]:
            rows.append(f"<li>{e(i['text'])} <em>[{STATE_WORD[i['state']]}]</em></li>")
        rows.append("</ul>")
    src = {m["id"]: m for m in st["messages"]}
    proof = "".join(f"<tr><td>{e(p['label'])}</td><td>&ldquo;{e(p['quote'])}&rdquo;</td><td>{e(src.get(p['message_id'], {}).get('label', ''))}</td><td>{p['quote_start']}&ndash;{p['quote_end']}</td></tr>"
                    for p in st["points"] if p["state"] == "confirmed" and p["quote"])
    qs = "".join(f"<li>{e(q['question'])}</li>" for q in st["questions"]["first_round"])
    ver = "".join(f"<li>Version {v['number']}: {e(v['approved_at'])} ({e(v['reason'])})</li>" for v in st["versions"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Brief: {e(st['title'])}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:800px;margin:2rem auto;padding:0 1rem;color:#111}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #bbb;padding:6px 8px;text-align:left;font-size:14px}}
h1{{margin-bottom:0}}.meta{{color:#555}}@media print{{a{{display:none}}}}</style></head><body>
<h1>Project brief: {e(st['title'])}</h1><p class="meta">{'Version ' + str(st['current_version']) + ' &middot; ' if st['current_version'] else 'Draft &middot; '}Generated by BriefReady. Status: {'READY' if st['readiness']['ready'] else 'NOT READY'}</p>
{''.join(rows)}<h2>Questions for the client</h2><ol>{qs or '<li>None open</li>'}</ol>
<h2>Verification appendix</h2><p>{st['evidence']['verified']} of {st['evidence']['confirmed']} confirmed points have a verified quote. Quote checking proves the wording exists, not that it was understood.</p>
<table><tr><th>Point</th><th>Client wording</th><th>Message</th><th>Characters</th></tr>{proof}</table>
<h2>Versions</h2><ul>{ver or '<li>Not approved yet</li>'}</ul></body></html>"""
