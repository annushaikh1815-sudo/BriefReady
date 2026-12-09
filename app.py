"""BriefReady: Flask app. Run with:  python app.py   then open http://127.0.0.1:5000"""
import os
import secrets
import time

from flask import Flask, Response, g, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

BASE = os.path.dirname(os.path.abspath(__file__))


def _load_env():
    path = os.path.join(BASE, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

import db  # noqa: E402
import workflow as wf  # noqa: E402
from extract import analyze, ai, load_samples  # noqa: E402

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)   # correct https detection behind Render / Railway
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
MAX_CHARS = 20000
db.init()


@app.before_request
def _owner():
    """Each browser gets a private random id (cookie). A visitor can only open projects created with that id."""
    g.owner = request.cookies.get("br_owner") or ""
    g.new_owner = False
    if len(g.owner) < 16:
        g.owner, g.new_owner = secrets.token_urlsafe(16), True
    pid = (request.view_args or {}).get("pid")
    if pid is not None and request.path.startswith("/api/project/") and not wf.owns(pid, g.owner):
        return err(404, "not_found", "That project was not found. It may have been deleted.", 404)


@app.after_request
def _headers(resp):
    if g.get("new_owner"):
        resp.set_cookie("br_owner", g.owner, max_age=60 * 60 * 24 * 365, httponly=True, samesite="Lax", secure=request.is_secure)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    # Public client pages are intentionally previewed inside BriefReady's phone modal.
    # Allow same-origin framing for those two pages only; keep every other page blocked.
    if request.path.startswith(("/c/", "/a/")):
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    else:
        resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")   # client links carry a secret token in the URL
    return resp


def err(code, error, message, status=400, **extra):
    return jsonify(dict(ok=False, error=error, message=message, **extra)), status


@app.errorhandler(404)
def _404(_e):
    if request.path.startswith("/api/"):
        return err(404, "not_found", "That item was not found.", 404)
    return render_template("message.html", title="Page not found", body="That page does not exist. Go back to BriefReady and start again."), 404


@app.errorhandler(413)
def _413(_e):
    return err(413, "too_big", "That is too large. Please paste less text.", 413)


@app.errorhandler(Exception)
def _500(e):
    app.logger.exception(e)
    return err(500, "server", "Something went wrong on our side. Your text is safe, please try again.", 500)


def _json():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def _text(d, key="text"):
    t = (d.get(key) or "")
    if not isinstance(t, str):
        return None, "Please paste some text."
    t = t.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not t:
        return None, "Please paste the client's message first."
    if len(t) > MAX_CHARS:
        return None, f"That is {len(t):,} characters. Please keep it under {MAX_CHARS:,}; paste the most important part."
    return t, None


def _proj(pid):
    return db.one("SELECT id, current_version FROM projects WHERE id=?", (pid,))


@app.get("/")
def index():
    return render_template("index.html", ai_on=ai.available())


@app.get("/c/<token>")
def client_page(token):
    return render_template("client.html", token=token)


@app.get("/api/samples")
def samples():
    s = load_samples()
    return jsonify({"samples": s["samples"], "demo": s["demo"], "ai": ai.available()})


@app.post("/api/analyze")
def api_analyze():
    d = _json()
    text, e = _text(d)
    if e:
        return err(400, "bad_input", e)
    t0 = time.time()
    result = analyze(text, "request", use_ai=bool(d.get("use_ai", True)))
    ms = int((time.time() - t0) * 1000)
    if not result["is_project_request"]:
        return jsonify(ok=False, error="no_project", message="I could not find a project request in this text.",
                       hint="Try something like: \"I want a website for my bakery with online orders, ready by 1 March.\"")
    pid = wf.create_project(text, result, bool(d.get("demo")), ms, g.owner)
    return jsonify(ok=True, id=pid, state=wf.get_state(pid))


@app.get("/api/projects")
def projects():
    rows = db.q("SELECT id,title,mode,created_at,current_version,is_demo FROM projects WHERE " + wf.OWN + " ORDER BY id DESC LIMIT 15", (g.owner,))
    return jsonify(ok=True, projects=rows)


@app.get("/api/project/<int:pid>")
def project(pid):
    st = wf.get_state(pid)
    if not st:
        return err(404, "not_found", "That project was not found. It may have been deleted.", 404)
    return jsonify(ok=True, state=st)


@app.delete("/api/project/<int:pid>")
def delete_project(pid):
    wf.delete_project(pid)
    return jsonify(ok=True)


@app.post("/api/delete-all")
def delete_all():
    n = wf.delete_all(owner=g.owner)
    return jsonify(ok=True, deleted=n)


@app.post("/api/project/<int:pid>/reply")
def reply(pid):
    if not _proj(pid):
        return err(404, "not_found", "Project not found.", 404)
    d = _json()
    text, e = _text(d)
    if e:
        return err(400, "bad_input", e)
    result = analyze(text, "reply", use_ai=bool(d.get("use_ai", True)))
    out = wf.apply_reply(pid, text, result)
    diff = out["diff"]
    if not (diff["resolved"] or diff["updated"] or diff["new"]):
        return jsonify(ok=True, empty=True, message="I could not match anything in this reply to the open items. "
                       "The reply was saved. Try a reply that states a date, a payment method, or who sends what.",
                       state=wf.get_state(pid), diff=diff)
    return jsonify(ok=True, diff=diff, state=wf.get_state(pid), notices=result["notices"])


@app.post("/api/project/<int:pid>/edit")
def edit(pid):
    d = _json()
    try:
        rid = int(d.get("req_id"))
    except (TypeError, ValueError):
        return err(400, "bad_input", "Missing point.")
    out = wf.edit_requirement(pid, rid, d.get("value"))
    if not out["ok"]:
        return jsonify(out), 400
    last = db.one("SELECT MAX(id) AS h FROM history WHERE project_id=? AND changed_by='user' AND undone=0", (pid,))["h"]
    return jsonify(ok=True, history_id=last, state=wf.get_state(pid))


@app.post("/api/project/<int:pid>/undo")
def undo(pid):
    out = wf.undo_edit(pid, _json().get("history_id"))
    if not out["ok"]:
        return jsonify(out), 400
    return jsonify(ok=True, state=wf.get_state(pid))


@app.post("/api/project/<int:pid>/approve")
def approve(pid):
    out = wf.approve(pid, bool(_json().get("force")))
    if not out["ok"]:
        return jsonify(out), 409 if out.get("error") == "not_ready" else 400
    return jsonify(ok=True, state=wf.get_state(pid))


@app.post("/api/project/<int:pid>/changes")
def changes(pid):
    d = _json()
    text, e = _text(d)
    if e:
        return err(400, "bad_input", e)
    out = wf.propose_changes(pid, text)
    if not out["ok"]:
        return jsonify(out), 400
    msg = None if out["count"] else ("No scope change found in that message. Nothing needs your attention. "
                                     "(Tip: phrases like 'add X', 'remove Y' or 'move the deadline to 20 Feb' are detected.)")
    return jsonify(ok=True, count=out["count"], message=msg, state=wf.get_state(pid))


@app.post("/api/project/<int:pid>/changes/<int:cid>/<action>")
def change_action(pid, cid, action):
    if action not in ("accept", "dismiss"):
        return err(404, "not_found", "Unknown action.", 404)
    out = wf.accept_change(pid, cid) if action == "accept" else wf.dismiss_change(pid, cid)
    if not out["ok"]:
        return jsonify(out), 400
    return jsonify(ok=True, state=wf.get_state(pid))


@app.post("/api/project/<int:pid>/share")
def share(pid):
    out = wf.create_share(pid)
    if not out["ok"]:
        return jsonify(out), 400
    return jsonify(ok=True, token=out["token"], path=f"/c/{out['token']}", state=wf.get_state(pid))


@app.post("/api/project/<int:pid>/share/revoke")
def share_revoke(pid):
    wf.revoke_share(pid)
    return jsonify(ok=True, state=wf.get_state(pid))


@app.get("/api/client/<token>")
def client_data(token):
    v = wf.client_view(token)
    if not v:
        return err(410, "revoked", "This link is no longer active.", 410)
    return jsonify(ok=True, **v)


@app.post("/api/client/<token>/answer")
def client_answer(token):
    link = db.one("SELECT * FROM share_links WHERE token=?", (token,))
    if not link or link["revoked"]:
        return err(410, "revoked", "This link is no longer active.", 410)
    answers = _json().get("answers")
    if not isinstance(answers, dict):
        return err(400, "bad_input", "Please answer at least one question.")
    out = wf.apply_answers(link["project_id"], answers)
    if not out["ok"]:
        return jsonify(out), 400
    return jsonify(ok=True)


@app.get("/health")
def health():
    return jsonify(ok=True, ai=ai.available())


@app.post("/api/project/<int:pid>/signoff-link")
def signoff_link(pid):
    out = wf.create_signoff_link(pid)
    if not out["ok"]:
        return jsonify(out), 400
    return jsonify(ok=True, token=out["token"], path=f"/a/{out['token']}", state=wf.get_state(pid))


@app.post("/api/project/<int:pid>/signoff-link/revoke")
def signoff_revoke(pid):
    wf.revoke_signoff(pid)
    return jsonify(ok=True, state=wf.get_state(pid))


@app.get("/a/<token>")
def signoff_page(token):
    return render_template("signoff.html", token=token)


@app.get("/api/signoff/<token>")
def signoff_data(token):
    v = wf.signoff_view(token)
    if not v:
        return err(410, "revoked", "This link is no longer active.", 410)
    return jsonify(ok=True, **v)


@app.post("/api/signoff/<token>/agree")
def signoff_agree(token):
    out = wf.agree_signoff(token, _json().get("name"))
    if not out["ok"]:
        return jsonify(out), 410 if out.get("error") == "revoked" else 400
    return jsonify(out)


@app.post("/api/verifier-demo")
def verifier_demo():
    """Works with no project: paste (or use the default) message and watch invented quotes get rejected."""
    d = _json()
    t = d.get("text")
    if t is not None and not isinstance(t, str):
        return err(400, "bad_input", "Please paste some text.")
    if t and len(t) > MAX_CHARS:
        return err(400, "bad_input", "That text is too long for the demo.")
    return jsonify(ok=True, **wf.verifier_demo(t))


@app.get("/api/ai-status")
def ai_status():
    """Tells the UI (and judges) whether Gemini is configured and when it last worked. Never returns the key."""
    return jsonify(ok=True, **ai.status())


@app.post("/api/ai-check")
def ai_check():
    """Run one live Gemini call on a short built-in message and report what happened (rate limited)."""
    return jsonify(ok=True, **ai.live_check())


@app.post("/api/project/<int:pid>/test-verifier")
def test_verifier(pid):
    out = wf.test_verifier(pid)
    if out is None:
        return err(404, "not_found", "Project not found.", 404)
    return jsonify(ok=True, result=out)


@app.post("/api/project/<int:pid>/feedback")
def feedback(pid):
    d = _json()
    try:
        wf.add_feedback(pid, d.get("rating") or 3, d.get("useful"), d.get("missed"), d.get("role"), d.get("quote_ok"))
    except (TypeError, ValueError):
        return err(400, "bad_input", "Please choose a rating.")
    return jsonify(ok=True)


@app.post("/api/project/<int:pid>/metric")
def metric(pid):
    d = _json()
    return jsonify(wf.add_metric(pid, d.get("event"), d.get("value")))


@app.get("/api/evidence")
def evidence():
    return jsonify(ok=True, summary=wf.evidence_summary(g.owner))


@app.get("/api/evidence.md")
def evidence_md():
    return Response(wf.evidence_markdown(wf.evidence_summary(g.owner)), mimetype="text/markdown",
                    headers={"Content-Disposition": "attachment; filename=BriefReady_evidence.md"})


@app.get("/api/project/<int:pid>/export.<fmt>")
def export(pid, fmt):
    st = wf.get_state(pid)
    if not st:
        return err(404, "not_found", "Project not found.", 404)
    if fmt == "md":
        return Response(wf.export_markdown(st), mimetype="text/markdown",
                        headers={"Content-Disposition": f"attachment; filename=brief_{pid}.md"})
    if fmt == "html":
        return Response(wf.export_html(st), mimetype="text/html")
    return err(404, "not_found", "Unknown format.", 404)


@app.post("/api/demo/reset")
def demo_reset():
    wf.delete_all(demo_only=True, owner=g.owner)
    s = load_samples()["samples"][0]["text"]
    result = analyze(s, "request", use_ai=False)
    pid = wf.create_project(s, result, True, 0, g.owner)
    return jsonify(ok=True, id=pid, state=wf.get_state(pid))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    print(f"\n  BriefReady running at http://127.0.0.1:{port}  (AI: {'on' if ai.available() else 'off, offline mode'})\n")
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=port, debug=False)
