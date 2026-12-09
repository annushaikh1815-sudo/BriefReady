"""The live-check machinery, exercised with a fake Gemini transport (no key, no network)."""
import json
import re

import pytest
from extract import ai, analyze


def fake_gemini(extra_points=None):
    """Behaves like the Gemini REST API: reads <message>, answers with schema-shaped JSON whose quotes are real."""
    def post(url, body, key, timeout=20):
        msg = body["contents"][-1]["parts"][0]["text"]
        text = re.search(r"<message>(.*)</message>", msg, re.S).group(1)
        pts = []
        m = re.search(r"website|blog|logo|app", text, re.I)
        if m:
            pts.append({"category": "deliverable", "value": m.group(0), "state": "confirmed", "quote": m.group(0), "blocking": True})
        pts += (extra_points or [])
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"is_project_request": True, "project_type": "website", "points": pts})}]}}]}
    return post


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    ai._LAST.update(ok=None, at=None, detail=None, latency_ms=None)
    ai._LAST_CHECK.update(t=0.0, n=0)


def test_status_never_contains_the_key():
    s = ai.status()
    assert s["configured"] is True and "test-key" not in json.dumps(s)


def test_live_check_passes_with_a_well_behaved_model():
    out = ai.live_check(post=fake_gemini())
    assert out["ran"] and out["live"] and out["pass"]
    assert all(c["confirmed"] == c["confirmed_and_verified"] for c in out["cases"])
    assert ai.status()["last_ok"] is True


def test_live_check_is_rate_limited():
    ai.live_check(post=fake_gemini())
    again = ai.live_check(post=fake_gemini())
    assert again["ran"] is False


def test_invented_quote_from_the_model_is_rejected():
    invented = [{"category": "feature", "value": "Free lifetime maintenance", "state": "confirmed",
                 "quote": "the client agreed to free lifetime maintenance", "blocking": False}]
    r = analyze("Build a blog for my cafe.", use_ai=True, ai_post=fake_gemini(invented))
    assert r["mode"] == "ai"
    bad = [p for p in r["points"] if "lifetime" in (p.get("value") or "").lower()]
    assert bad and all(p["state"] != "confirmed" and not p["verified"] for p in bad)
    assert r["verification"]["downgraded"] >= 1


def test_failure_is_recorded_and_offline_engine_still_answers(monkeypatch):
    import urllib.error

    def boom(url, body, key, timeout=20):
        raise urllib.error.HTTPError(url, 403, "forbidden", {}, None)
    monkeypatch.setattr(ai.time, "sleep", lambda s: None)
    r = analyze("I want a website for my bakery.", use_ai=True, ai_post=boom)
    assert r["mode"] == "offline" and r["is_project_request"]
    assert ai.status()["last_ok"] is False and "403" in ai.status()["last_detail"]


def test_endpoints(monkeypatch):
    import app as appmod
    c = appmod.app.test_client()
    assert c.get("/api/ai-status").get_json()["configured"] is True
    d = c.post("/api/verifier-demo", json={}).get_json()
    assert d["ok"] and d["passed"]
    labels = {r["label"]: r for r in d["results"]}
    assert labels["Invented quote"]["result"] == "unclear" and labels["Genuine quote"]["result"] == "confirmed"
    d2 = c.post("/api/verifier-demo", json={"text": "Make me a logo, PNG please."}).get_json()
    assert d2["passed"]
