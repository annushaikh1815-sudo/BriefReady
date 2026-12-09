"""Round 2 upgrades: extractor fixes, richer reply and change detection, visitor separation, client sign-off."""
from extract import analyze

G1 = ("I want an online shopping website for my clothing business. It should look modern, have customer login "
      "and product browsing, and should be completed ASAP. I also want customers to make payments.")


def pts(r):
    return {p["key"]: p for p in (r["points"] if "points" in r else r)}


def new(client, text=G1):
    d = client.post("/api/analyze", json={"text": text, "use_ai": False}).get_json()
    assert d["ok"], d
    return d["id"]


def test_bare_budget_and_k_suffix():
    k = pts(analyze("Need a website for my cafe. Budget is 25000 and we launch on 1 March.", use_ai=False))
    assert k["budget"]["state"] == "confirmed" and k["budget"]["value"] == "25000" and k["budget"]["verified"]
    k = pts(analyze("Need a website for my cafe. Budget around 40k.", use_ai=False))
    assert k["budget"]["value"] == "40k"


def test_event_deadline_is_unclear_not_missing():
    k = pts(analyze("Need a website for my shop, ready before Diwali.", use_ai=False))
    assert k["deadline"]["state"] == "unclear" and k["deadline"]["quote"].lower() == "before diwali"
    assert "exact date" in k["deadline"]["question"]


def test_aws_account_is_not_customer_login():
    k = pts(analyze("Build a chatbot for our FAQ and use our AWS account.", use_ai=False))
    assert "feature:login" not in k
    assert "feature:login" in pts(analyze("Website where customers can create an account and log in.", use_ai=False))


def test_question_is_not_a_responsibility_and_formats_found():
    k = pts(analyze("Can you design a logo for my startup? Final files in PNG and SVG.", use_ai=False))
    assert k["responsibilities"]["state"] == "missing"
    assert k["feature:formats"]["value"] == "PNG, SVG" and k["feature:formats"]["verified"]


def test_page_list_and_menu_page():
    assert pts(analyze("Website for my bakery with a menu page and contact form.", use_ai=False))["scope"]["state"] == "confirmed"
    k = pts(analyze("Website with Home, Shop, About and Contact pages.", use_ai=False))
    assert k["scope"]["state"] == "confirmed" and "Contact pages" in k["scope"]["value"]


def test_reply_pages_and_event_update(client):
    pid = new(client)
    d = client.post(f"/api/project/{pid}/reply", json={"text": "It needs Home, Shop, About and Contact pages.", "use_ai": False}).get_json()
    assert [x["label"] for x in d["diff"]["resolved"]] == ["Pages and scope"]
    d = client.post(f"/api/project/{pid}/reply", json={"text": "We need it live before Diwali.", "use_ai": False}).get_json()
    up = d["diff"]["updated"][0]
    assert up["label"] == "Deadline" and "before Diwali" in up["new"]
    st = d["state"]
    assert {p["key"]: p for p in st["points"]}["deadline"]["state"] == "unclear"


def test_change_variants(client):
    pid = new(client)
    client.post(f"/api/project/{pid}/approve", json={"force": True})
    d = client.post(f"/api/project/{pid}/changes", json={"text": "Can we also have a wishlist and reviews?"}).get_json()
    assert {c["label"] for c in d["state"]["changes"]} == {"Wishlist", "Reviews and ratings"}
    for c in d["state"]["changes"]:
        client.post(f"/api/project/{pid}/changes/{c['id']}/dismiss")
    d = client.post(f"/api/project/{pid}/changes", json={"text": "Please make the launch 1 March"}).get_json()
    assert any(c["kind"] == "CHANGED" and c["new_value"] == "1 March" for c in d["state"]["changes"])
    d = client.post(f"/api/project/{pid}/changes", json={"text": "Make the logo bigger and change the colours to blue"}).get_json()
    assert any(c["key"] == "design" and c["new_value"] == "blue" for c in d["state"]["changes"])


def test_visitors_cannot_see_each_other(client):
    import app as appmod
    pid = new(client)
    other = appmod.app.test_client()
    assert other.get(f"/api/project/{pid}").status_code == 404
    assert other.get(f"/api/project/{pid}/export.md").status_code == 404
    assert other.post(f"/api/project/{pid}/reply", json={"text": "hello"}).status_code == 404
    assert other.delete(f"/api/project/{pid}").status_code == 404
    assert other.get("/api/projects").get_json()["projects"] == []
    other.post("/api/delete-all")
    assert client.get(f"/api/project/{pid}").status_code == 200
    assert len(client.get("/api/projects").get_json()["projects"]) == 1
    assert other.get("/api/evidence").get_json()["summary"]["projects_real"] == 0


def test_signoff_flow(client):
    pid = new(client)
    assert client.post(f"/api/project/{pid}/signoff-link").status_code == 400          # not approved yet
    client.post(f"/api/project/{pid}/approve", json={"force": True})
    s = client.post(f"/api/project/{pid}/signoff-link").get_json()
    token = s["token"]
    assert s["ok"] and len(token) >= 16 and s["state"]["signoff"]["agreed_current"] is False
    v = client.get(f"/api/signoff/{token}").get_json()
    assert v["version"] == 1 and v["agreed"] and v["open_items"] and all("quote" in a for a in v["agreed"])
    assert client.get(f"/a/{token}").status_code == 200
    assert client.post(f"/api/signoff/{token}/agree", json={"name": " "}).status_code == 400
    r = client.post(f"/api/signoff/{token}/agree", json={"name": "Ravi Kumar"}).get_json()
    assert r["ok"] and r["version"] == 1 and len(r["fingerprint"]) == 16
    assert client.post(f"/api/signoff/{token}/agree", json={"name": "ravi  kumar"}).get_json()["already"] is True
    st = client.get(f"/api/project/{pid}").get_json()["state"]
    assert st["signoff"]["agreed_current"] and st["signoff"]["current"][0]["name"] == "Ravi Kumar"
    assert "CLIENT AGREEMENT" in client.get(f"/api/project/{pid}/export.md").get_data(as_text=True)
    # a scope change creates Version 2, which the client has NOT agreed to yet
    d = client.post(f"/api/project/{pid}/changes", json={"text": "Add order tracking."}).get_json()
    client.post(f"/api/project/{pid}/changes/{d['state']['changes'][0]['id']}/accept")
    so = client.get(f"/api/project/{pid}").get_json()["state"]["signoff"]
    assert so["version"] == 2 and so["agreed_current"] is False and so["older"][0]["version"] == 1
    client.post(f"/api/project/{pid}/signoff-link/revoke")
    assert client.get(f"/api/signoff/{token}").status_code == 410
    assert client.post(f"/api/signoff/{token}/agree", json={"name": "Ravi Kumar"}).status_code == 410


def test_health_and_security_headers(client):
    r = client.get("/health")
    assert r.get_json()["ok"] is True and r.headers["Referrer-Policy"] == "no-referrer" and r.headers["X-Frame-Options"] == "DENY"


def test_no_duplicate_points():
    import collections
    for text in (G1, "I run a bakery. Need a website with a menu page and online ordering. Must be mobile friendly and responsive. Budget is 25000."):
        c = collections.Counter(p["key"] for p in analyze(text, use_ai=False)["points"])
        assert [k for k, n in c.items() if n > 1] == []
