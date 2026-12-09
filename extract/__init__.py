"""Analysis pipeline: rules (always) + optional Gemini, then deterministic verification.

mode values returned: 'sample' (cached known sample), 'offline' (rule engine only), 'ai' (Gemini + verified).
"""
import hashlib
import json
import os

from . import ai, boost, rules, semantic, verifier

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_samples():
    with open(os.path.join(BASE, "data", "samples.json"), encoding="utf-8") as f:
        return json.load(f)


def _h(text):
    return hashlib.sha256(rules.normalize_text(text).strip().encode("utf-8")).hexdigest()


def is_sample(text):
    try:
        return _h(text) in {_h(s["text"]) for s in load_samples()["samples"] + load_samples().get("demo", [])}
    except Exception:
        return False


def _merge(ai_points, rule_points):
    """AI points are primary. Anything blocking the AI skipped is filled from the rule engine, never invented."""
    have = {p["category"] for p in ai_points if p["category"] not in ("feature", "exclusion", "risk", "conflict")}
    merged = list(ai_points)
    for rp in rule_points:
        if rp["category"] in ("feature", "exclusion", "risk", "conflict", "forgotten"):
            if rp["category"] in ("forgotten",) or rp["key"] not in {p["key"] for p in merged}:
                merged.append(rp)
        elif rp["category"] not in have:
            merged.append(rp)
    return merged


def _fix_deliverable(text, points):
    """If the known-word match missed the thing being asked for (or picked a later noun), use the sentence structure."""
    found = semantic.find_deliverable(text)
    if not found:
        return points
    cur = next((p for p in points if p["category"] == "deliverable"), None)
    s, e = found["span"]
    inside = cur is not None and cur.get("quote_start") is not None and s <= cur["quote_start"] and cur["quote_end"] <= e
    if cur is not None and cur["state"] == "confirmed" and (inside or (cur.get("quote_start") or 0) <= s):
        return points
    new = rules._pt("deliverable", "confirmed", text, (s, e), label="Project", value=found["value"],
                    how="Client named what they want built (read from sentence structure)")
    new["source"] = "semantic"
    return [new if p is cur else p for p in points] if cur is not None else [new] + points


def analyze(text, kind="request", use_ai=True, ai_post=None):
    text = rules.normalize_text(text)
    base = rules.analyze(text, kind)
    if kind == "request" and not base["is_project_request"]:
        # no known project word: read the sentence structure instead ("Need a CRM for my dental clinic")
        found = semantic.find_deliverable(text)
        if found:
            base = rules.analyze(text, kind, hint=found)
    base["points"] = boost.apply(text, base["points"])
    if kind == "request" and base["is_project_request"]:
        base["points"] = _fix_deliverable(text, base["points"])
    base["points"] = semantic.apply(text, base["points"])
    notices = list(base["notices"])
    sample = kind == "request" and is_sample(text)
    mode = "sample" if sample else "offline"
    points = base["points"]
    ptype = base["project_type"]
    is_project = base["is_project_request"]

    if base["is_project_request"] and use_ai and not sample and (ai.available() or ai_post):
        try:
            kw = {"post": ai_post} if ai_post else {}
            data = ai.call_model(text, **kw)
            if data.get("is_project_request", True):
                ai_pts = ai.to_points(data, None)
                if ai_pts:
                    points = _merge(ai_pts, points) if kind == "request" else ai_pts
                    ptype = data.get("project_type") if data.get("project_type") in rules.CHECK else ptype
                    mode = "ai"
        except ai.AIUnavailable as e:
            notices.append("The AI service was unavailable, so the simpler offline analysis was used (" + str(e) + ").")
        except Exception:
            notices.append("The AI service returned something unusable, so the simpler offline analysis was used.")
    report = verifier.verify_points(points, text)
    for p in points:
        p.setdefault("source", "rules" if mode != "ai" else "rules")
    if not is_project:
        notices.append("No project request was found in this text.")
    return {"is_project_request": is_project, "project_type": ptype, "points": points,
            "notices": notices, "mode": mode, "verification": report}
