"""Extra rules that catch details the base rule engine missed. Every point still goes through the verifier."""
import re
from . import rules

FEST = r"diwali|holi|eid|christmas|new year|navratri|onam|pongal|ugadi|dussehra|ramadan|black friday"
PG = r"home|shop|store|products?|about|contact|services?|blog|gallery|pricing|faq|menu|cart|checkout|login|portfolio|team"
SEP = r"\s*(?:,\s*and|,|&|and)\s*"
BUD_RX = re.compile(r"\bbudget\b[^.\n]{0,12}?(?:rs\.?|₹|\$|inr)?\s?(\d[\d,]*(?:\.\d+)?\s?(?:k|l|lakh|lakhs|thousand)?)(?![\w])", re.I)
REL_RX = re.compile(r"\b(?:before|by|around|after|till|until)\s+(?:the\s+)?(?:%s)\b|\b(?:by\s+)?(?:the\s+)?end of (?:this|next)\s+(?:week|month|year)\b|\bnext\s+(?:week|month)\b" % FEST, re.I)
PAGES_RX = re.compile(r"\b(?:%s)(?:%s(?:%s))+\s+pages?\b" % (PG, SEP, PG), re.I)
ONE_PAGE_RX = re.compile(r"\b(?:%s)\s+page\b" % PG, re.I)
CLOUD_BEFORE = re.compile(r"(?:aws|google|github|cloud|bank|gmail|azure|our|your|company|existing)\s*$", re.I)
MOBILE_RX = re.compile(r"mobile[- ]friendly|responsive|works? (?:well )?on (?:mobile|phones?)", re.I)
ORDER_RX = re.compile(r"online orders?|online ordering|order online|take orders online", re.I)


def apply(text, points):
    def cat(c):
        return [p for p in points if p["category"] == c]

    def drop(pred):
        points[:] = [p for p in points if not pred(p)]

    # budget written as a bare number: "Budget is 25000"
    if not any(p["state"] == "confirmed" for p in cat("budget")):
        m = BUD_RX.search(text)
        if m:
            drop(lambda p: p["category"] == "budget")
            points.append(rules._pt("budget", "confirmed", text, (m.start(), m.end()), label="Budget", value=m.group(1).strip(),
                                    blocking=False, how="Budget amount stated by the client"))
    # relative deadlines: "before Diwali", "end of next month" are not dates
    if not any(p["state"] != "missing" for p in cat("deadline")):
        m = REL_RX.search(text)
        if m:
            drop(lambda p: p["category"] == "deadline")
            points.append(rules._pt("deadline", "unclear", text, (m.start(), m.end()), label="Deadline",
                                    question="What exact date must it be live?", example="e.g. 15 January 2027",
                                    how="A festival or relative time is not a date"))
    # page lists
    if not any(p["state"] == "confirmed" for p in cat("scope")):
        m = PAGES_RX.search(text)
        if m:
            drop(lambda p: p["category"] == "scope")
            points.append(rules._pt("scope", "confirmed", text, (m.start(), m.end()), label="Pages and scope",
                                    value=m.group(0), how="Pages listed by the client"))
        elif not cat("scope") or all(p["state"] == "missing" for p in cat("scope")):
            m = ONE_PAGE_RX.search(text)
            if m:
                drop(lambda p: p["category"] == "scope")
                points.append(rules._pt("scope", "unclear", text, (m.start(), m.end()), label="Pages and scope",
                                        question="Is this the only page, or which other pages are needed?",
                                        example="e.g. Home, Menu, About, Contact", how="Only one page was named"))
    # "AWS account" is not a customer login
    drop(lambda p: p["key"] == "feature:login" and (p.get("quote") or "").lower() in ("account", "accounts")
         and CLOUD_BEFORE.search(text[max(0, (p.get("quote_start") or 0) - 14):(p.get("quote_start") or 0)]))
    # extra features
    labels = " ".join((p.get("label") or "").lower() for p in cat("feature"))
    m = MOBILE_RX.search(text)
    if m and not any(p["key"] == "feature:mobile-friendly" for p in points):
        drop(lambda p: p["category"] == "forgotten" and "mobile" in (p.get("label") or "").lower())
        points.append(rules._pt("feature", "confirmed", text, (m.start(), m.end()), key="feature:mobile-friendly",
                                label="Mobile-friendly layout", value="Mobile-friendly layout", blocking=False))
    m = ORDER_RX.search(text)
    if m and "order" not in labels and "shopping" not in labels:
        points.append(rules._pt("feature", "confirmed", text, (m.start(), m.end()), key="feature:online-ordering",
                                label="Online ordering", value="Online ordering", blocking=False))
    return points
