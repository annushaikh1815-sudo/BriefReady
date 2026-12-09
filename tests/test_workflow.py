"""Workflow: reply loop (G2), approval and change alerts (G3), edits/undo, client link, evidence lab."""
G1 = ("I want an online shopping website for my clothing business. It should look modern, have customer login "
      "and product browsing, and should be completed ASAP. I also want customers to make payments.")
G2 = "Please launch by 15 January. Customers should pay by UPI and card. I will send product photos, you write the text."
G3 = "Add order tracking and remove customer login."


def new(client, text=G1):
    d = client.post("/api/analyze", json={"text": text, "use_ai": False}).get_json()
    assert d["ok"], d
    return d["id"], d["state"]


def pts(st):
    return {p["key"]: p for p in st["points"]}


def test_analyze_validation(client):
    assert client.post("/api/analyze", json={"text": "   "}).status_code == 400
    d = client.post("/api/analyze", json={"text": "Hey, how are you? Lunch tomorrow?"}).get_json()
    assert d["ok"] is False and d["error"] == "no_project" and d["hint"]
    assert client.post("/api/analyze", json={"text": "x" * 20001}).status_code == 400


def test_g1_not_ready_with_blockers(client):
    _, st = new(client)
    assert st["readiness"]["ready"] is False
    labels = {b["label"] for b in st["readiness"]["blockers"]}
    assert {"Deadline", "Pages and scope", "Content and responsibilities", "Definition of done"} <= labels
    assert st["evidence"]["integrity_violations"] == 0


def test_g2_reply_loop_and_history(client):
    pid, _ = new(client)
    d = client.post(f"/api/project/{pid}/reply", json={"text": G2, "use_ai": False}).get_json()
    assert d["ok"]
    k = pts(d["state"])
    assert k["deadline"]["state"] == "confirmed" and k["deadline"]["value"] == "15 January" and k["deadline"]["verified"]
    assert k["payment_methods"]["state"] == "confirmed" and k["responsibilities"]["state"] == "confirmed"
    hist = [h for h in d["state"]["history"] if h["label"] == "Deadline"]
    assert hist and hist[-1]["old_quote"] == "completed ASAP" and hist[-1]["new_value"] == "15 January"
    left = {b["label"] for b in d["state"]["readiness"]["blockers"]}
    assert left == {"Pages and scope", "Definition of done"}
    # the new quote lives in the REPLY message, not the original
    msgs = {m["id"]: m for m in d["state"]["messages"]}
    dl = k["deadline"]
    assert msgs[dl["message_id"]]["text"][dl["quote_start"]:dl["quote_end"]] == dl["quote"]


def test_g3_change_alert_and_versions(client):
    pid, _ = new(client)
    assert client.post(f"/api/project/{pid}/changes", json={"text": G3}).status_code == 400   # not approved yet
    assert client.post(f"/api/project/{pid}/approve", json={}).status_code == 409             # open blockers
    d = client.post(f"/api/project/{pid}/approve", json={"force": True}).get_json()
    assert d["ok"] and d["state"]["current_version"] == 1
    before = [dict(c) for c in d["state"]["versions"][0]["snapshot"]]
    d = client.post(f"/api/project/{pid}/changes", json={"text": G3}).get_json()
    ch = {c["kind"]: c for c in d["state"]["changes"]}
    assert set(ch) == {"ADDED", "REMOVED"} and ch["ADDED"]["label"] == "Order tracking"
    assert d["state"]["current_version"] == 1 and pts(d["state"])["feature:login"]["state"] == "confirmed"   # nothing applied yet
    for c in d["state"]["changes"]:
        r = client.post(f"/api/project/{pid}/changes/{c['id']}/accept").get_json()
        assert r["ok"]
    st = r["state"]
    assert st["current_version"] == 3
    assert pts(st)["feature:login"]["state"] == "removed" and pts(st)["feature:tracking"]["state"] == "confirmed"
    assert st["versions"][0]["snapshot"] == before                       # Version 1 never changes
    assert st["scope"]["added"] == 1 and st["scope"]["removed"] == 1
    assert client.post(f"/api/project/{pid}/changes/{ch['ADDED']['id']}/accept").status_code == 400   # already handled


def test_deadline_change_proposal(client):
    pid, _ = new(client)
    client.post(f"/api/project/{pid}/reply", json={"text": G2, "use_ai": False})
    client.post(f"/api/project/{pid}/approve", json={"force": True})
    d = client.post(f"/api/project/{pid}/changes", json={"text": "Can you move the deadline to 20 February?"}).get_json()
    c = d["state"]["changes"][0]
    assert c["kind"] == "CHANGED" and c["old_value"] == "15 January" and c["new_value"] == "20 February"


def test_edit_is_user_note_and_undo(client):
    pid, st = new(client)
    design = pts(st)["design"]
    d = client.post(f"/api/project/{pid}/edit", json={"req_id": design["id"], "value": "Clean and minimal"}).get_json()
    p = pts(d["state"])["design"]
    assert p["state"] == "usernote" and p["user_note"] and p["verified"] in (True, False)
    assert "Clean and minimal" in d["state"]["brief_text"] and "User note" in d["state"]["brief_text"]
    assert client.post(f"/api/project/{pid}/edit", json={"req_id": design["id"], "value": "  "}).status_code == 400
    u = client.post(f"/api/project/{pid}/undo", json={"history_id": d["history_id"]}).get_json()
    assert u["ok"] and pts(u["state"])["design"]["state"] == "unclear"


def test_client_link_flow_and_revoke(client):
    pid, st = new(client)
    s = client.post(f"/api/project/{pid}/share").get_json()
    assert s["ok"] and len(s["token"]) >= 16
    v = client.get(f"/api/client/{s['token']}").get_json()
    assert v["ok"] and v["first_round"] and len(v["first_round"]) <= 6
    assert all(q["suggestions"] for q in v["first_round"])
    dl = next(q for q in v["first_round"] if q["category"] == "deadline")
    r = client.post(f"/api/client/{s['token']}/answer", json={"answers": {str(dl["req_id"]): "Please launch by 20 February"}}).get_json()
    assert r["ok"]
    after = client.get(f"/api/project/{pid}").get_json()["state"]
    assert pts(after)["deadline"]["value"] == "20 February" and pts(after)["deadline"]["verified"]
    # "not sure" answers never become facts
    sc = next(q for q in v["first_round"] if q["category"] == "scope")
    assert client.post(f"/api/client/{s['token']}/answer", json={"answers": {str(sc["req_id"]): "I am not sure, help me decide"}}).status_code == 400
    client.post(f"/api/project/{pid}/share/revoke")
    assert client.get(f"/api/client/{s['token']}").status_code == 410
    assert client.get("/api/client/doesnotexist").status_code == 410


def test_verifier_demo_endpoint(client):
    pid, _ = new(client)
    r = client.post(f"/api/project/{pid}/test-verifier").get_json()["result"]
    assert r["result_state"] == "unclear" and r["note"] == "Quote could not be verified" and r["real_verified"]


def test_xss_is_just_text(client):
    text = "I want a website <script>alert(1)</script> for my shop, ready by 1 March."
    pid, st = new(client, text)
    assert st["messages"][0]["text"] == text      # stored verbatim; the UI renders with textContent only
    page = client.get("/").get_data(as_text=True)
    assert "<script>alert(1)" not in page


def test_exports_and_delete(client):
    pid, _ = new(client)
    md = client.get(f"/api/project/{pid}/export.md").get_data(as_text=True)
    assert "VERIFICATION APPENDIX" in md and "characters" in md
    html = client.get(f"/api/project/{pid}/export.html").get_data(as_text=True)
    assert "Verification appendix" in html
    assert client.delete(f"/api/project/{pid}").get_json()["ok"]
    assert client.get(f"/api/project/{pid}").status_code == 404


def test_evidence_lab_honest_when_empty_and_counts_real(client):
    s = client.get("/api/evidence").get_json()["summary"]
    assert s["feedback_count"] == 0 and s["avg_rating"] is None and s["projects_real"] == 0
    assert "No data yet" in client.get("/api/evidence.md").get_data(as_text=True)
    pid, _ = new(client, "Need a website for my dentist clinic with appointment booking, ready by 1 March.")
    client.post(f"/api/project/{pid}/feedback", json={"rating": 4, "useful": True, "missed": "Loved the proof", "role": "freelancer", "quote_ok": True})
    s = client.get("/api/evidence").get_json()["summary"]
    assert s["projects_real"] == 1 and s["feedback_count"] == 1 and s["avg_rating"] == 4
    assert s["quotes"][0]["text"] == "Loved the proof" and s["evidence_integrity_violations"] == 0


def test_sample_and_demo_not_counted_as_real(client):
    from extract import load_samples
    client.post("/api/analyze", json={"text": load_samples()["samples"][0]["text"], "use_ai": False})
    client.post("/api/demo/reset")
    s = client.get("/api/evidence").get_json()["summary"]
    assert s["projects_real"] == 0 and s["projects_sample"] == 1 and s["projects_demo"] == 1


def test_delete_all(client):
    new(client); new(client)
    assert client.post("/api/delete-all").get_json()["deleted"] == 2
    assert client.get("/api/projects").get_json()["projects"] == []
