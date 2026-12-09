"""Deterministic rule engine (works with no AI and no internet).

It reads a client message and returns points: Confirmed / Unclear / Missing, each with the
exact quote it is based on. It never invents a value: if the text does not say it, it is Missing.
"""
import json
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name):
    with open(os.path.join(BASE, "data", name), encoding="utf-8") as f:
        return json.load(f)


VAGUE = _load("vague_terms.json")
CHECK = _load("checklists.json")

BLOCKING = {"scope", "deadline", "deliverable", "responsibilities", "definition_of_done"}
PRIORITY = {"conflict": 1, "deliverable": 1, "scope": 1, "deadline": 2, "payment_methods": 3,
            "responsibilities": 4, "definition_of_done": 5, "design": 6, "feature": 7,
            "budget": 8, "platform": 8, "risk": 9, "forgotten": 10}
WHY = {"conflict": "Two statements disagree", "deliverable": "Sets what we are building",
       "scope": "Sets the scope", "deadline": "Sets the plan",
       "payment_methods": "Affects a confirmed feature", "responsibilities": "Can block delivery",
       "definition_of_done": "Sets the definition of done", "design": "Guides design",
       "feature": "Decides whether it is in the first version", "budget": "Needed for a quote",
       "platform": "Decides the tools", "risk": "Vague wording hides extra work",
       "forgotten": "Commonly forgotten, causes surprises later"}


def _term_rx(terms, prefix=""):
    parts = [re.escape(t).replace(r"\-", "[- ]").replace(r"\ ", r"\s+")
             for t in sorted(terms, key=len, reverse=True)]
    return re.compile(r"\b" + prefix + r"(?:" + "|".join(parts) + r")\b", re.I)


DESIGN_RX = _term_rx(VAGUE["design"])
DEADLINE_VAGUE_RX = _term_rx(VAGUE["deadline"], prefix=r"(?:(?:completed|done|ready|delivered|finished|live)\s+)?")
BUDGET_VAGUE_RX = _term_rx(VAGUE["budget"])
RISK = [(r["id"], re.compile(r["pattern"], re.I), r["question"], r.get("example", "")) for r in VAGUE["risk"]]

# ---------------------------------------------------------------- project type / deliverable
HEADS = {
    "website": "website", "web site": "website", "site": "website", "web app": "website",
    "webapp": "website", "portal": "website", "landing page": "website", "blog": "website",
    "online store": "website", "online shop": "website", "ecommerce store": "website",
    "e-commerce store": "website", "app": "app", "mobile app": "app", "application": "app",
    "logo": "branding", "branding": "branding", "brand identity": "branding", "poster": "branding",
    "flyer": "branding", "banner": "branding", "business card": "branding",
    "video": "video", "animation": "video", "reel": "video",
    "seo": "marketing", "marketing campaign": "marketing", "social media": "marketing",
    "chatbot": "data_ai", "dashboard": "data_ai", "software": "general",
}
MODS = (r"online|mobile|e-?commerce|shopping|portfolio|booking|landing|one-page|single-page|multi-page|"
        r"static|dynamic|responsive|personal|business|company|corporate|news|food|delivery|android|ios|"
        r"web|full-stack|custom|new")
BUSINESS_WORDS = (r"business|company|startup|shop|store|salon|restaurant|clinic|brand|school|agency|team|"
                  r"firm|bakery|cafe|gym|studio|hotel|institute|academy|ngo")
_heads_alt = "|".join(re.escape(h).replace(r"\ ", r"\s+") for h in sorted(HEADS, key=len, reverse=True))
NOUN_RX = re.compile(
    r"\b(?:(?:" + MODS + r")\s+){0,3}(?P<head>" + _heads_alt + r")\b"
    r"(?:\s+for\s+(?:my|our|a|an|the)\s+(?:[a-z'-]+\s+){0,2}?(?:" + BUSINESS_WORDS + r"))?",
    re.I)

# ---------------------------------------------------------------- features
FEATURES = [
    ("login", "Customer login", r"\b(?:customer |user |client |member |student )?(?:log[- ]?in|sign[- ]?in|sign[- ]?up|registration)\b|\b(?:user|customer|member|client|student|login) accounts?\b|\b(?:have|create|make|open|need|with) (?:an? )?accounts?\b"),
    ("browse", "Product browsing", r"\bproduct (?:browsing|catalog(?:ue)?|listings?|search)\b|\bbrowse (?:the )?products\b|\bproducts? (?:catalog(?:ue)?|listing)\b"),
    ("payments", "Payments", r"\bcustomers? to (?:make |pay )?payments?\b|\b(?:online |fee |fees )?payments?\b|\bpay(?:ing)? online\b"),
    ("cart", "Cart and checkout", r"\b(?:shopping )?cart\b|\bcheckout\b"),
    ("booking", "Booking", r"\b(?:online )?(?:booking|bookings|appointments?|reservations?)(?:\s+(?:feature|system|option|facility))?\b|\bbook(?:ing)?\s+(?:a\s+)?(?:class(?:es)?|slot|table|room|ticket|session)s?\b"),
    ("dashboard", "Dashboard", r"\b(?:admin |user |analytics )?dashboard\b"),
    ("blog", "Blog", r"\bblogs?\b"),
    ("search", "Search", r"\bsearch(?: bar| feature| function(?:ality)?)?\b"),
    ("admin", "Admin panel", r"\badmin(?:istrator)? (?:panel|area|login|section)\b|\bcms\b|\bcontent management\b"),
    ("notifications", "Notifications", r"\b(?:push |email |sms )?notifications?\b"),
    ("chat", "Chat / messaging", r"\b(?:live )?chat(?:bot)?\b|\bmessaging\b|\bwhatsapp (?:button|integration)\b"),
    ("reviews", "Reviews and ratings", r"\b(?:customer |product )?(?:reviews?|ratings?|testimonials?)\b"),
    ("tracking", "Order tracking", r"\b(?:order|delivery|shipment|parcel) tracking\b|\btrack (?:my |their |the )?orders?\b"),
    ("contact", "Contact form", r"\bcontact (?:form|us)\b"),
    ("newsletter", "Newsletter", r"\bnewsletter\b|\bemail (?:sign[- ]?up|subscription)s?\b"),
    ("multilang", "Multi-language", r"\bmulti[- ]?language\b|\bmultiple languages\b"),
    ("analytics", "Analytics", r"\banalytics\b"),
    ("wishlist", "Wishlist", r"\bwish ?list\b"),
    ("gallery", "Gallery", r"\b(?:photo |image )?gallery\b"),
    ("maps", "Maps / location", r"\bgoogle maps\b|\bmap\b|\blocation (?:tracking|map)\b"),
    ("videos", "Video lessons", r"\b(?:class |video |lecture |recorded )(?:videos?|lessons?|classes)\b"),
    ("mobileapp", "Mobile app", r"\b(?:mobile |android |ios )?app\b"),
    ("subscription", "Subscriptions / membership", r"\bsubscriptions?\b|\bmemberships?\b"),
    ("invoice", "Invoices", r"\binvoic(?:e|es|ing)\b"),
    ("online-ordering", "Online ordering", r"\bonline (?:ordering|orders?)\b|\border(?:ing)? online\b|\bordering (?:system|feature)\b"),
    ("mobile-friendly", "Mobile-friendly layout", r"\bmobile[- ]?friendly\b|\bresponsive(?: design| layout)?\b"),
    ("upload", "File upload", r"\b(?:file |image |photo )?uploads?\b"),
]
FEATURES = [(k, lbl, re.compile(rx, re.I)) for k, lbl, rx in FEATURES]
FEATURE_LABEL = {k: lbl for k, lbl, _ in FEATURES}

HEDGE_RX = re.compile(r"\b(maybe|perhaps|might|possibly|if possible|not sure|optional|nice to have|could also|can also|later|phase 2|in future|future)\b", re.I)
NEG_BEFORE_RX = re.compile(r"\b(no|not|don'?t|do not|dont|without|skip|exclude|never|nahi)\b[^,.;\n]{0,25}$", re.I)
NEG_AFTER_RX = re.compile(r"^\W{0,3}(?:(?:is|are)\s+)?(?:not\s+|n't\s+)(?:needed|required|necessary)|^\W{0,3}(?:isn't|aren't)\s+(?:needed|required)|^\W{0,3}no need", re.I)
NEEDED_TAIL_RX = re.compile(r"^\s*(?:is |are )?(?:needed|required|necessary)", re.I)

# ---------------------------------------------------------------- dates and facts
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DATE = (r"(?:\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?" + MONTH + r"(?:\s+\d{4})?"
        r"|" + MONTH + r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?"
        r"|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
        r"|(?:in\s+)?(?:\d+|one|two|three|four|five|six|a|an)\s+(?:days?|weeks?|months?)"
        r"|next\s+(?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
        r"|end\s+of\s+(?:the\s+)?(?:next\s+|this\s+)?(?:week|month|year)|tomorrow|tonight|this\s+(?:week|month|weekend))")
DEADLINE_PREFIX = (r"(?:around|about|no later than|make it|latest by|by|before|on|until|till|within|due|in|deadline(?:\s+is)?|launch(?:ed)?(?:\s+(?:by|on))?|"
                   r"live(?:\s+(?:by|on))?|ready(?:\s+(?:by|on))?|deliver(?:ed|y)?(?:\s+(?:by|on))?|"
                   r"finish(?:ed)?(?:\s+by)?|complete(?:d)?\s+(?:by|in|within))")
DEADLINE_RX = re.compile(r"\b" + DEADLINE_PREFIX + r"\s+(?:the\s+)?(?P<date>" + DATE + r")\b", re.I)
DATE_ONLY_RX = re.compile(r"\b(?P<date>" + DATE + r")\b", re.I)

NUMS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}
ONEPAGE_RX = re.compile(r"\b(?:one|single|1)[- ]page\b", re.I)
NPAGES_RX = re.compile(r"\b(?P<n>\d{1,3}|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty)[- ](?:pages?|screens?)\b", re.I)
PAGELIST_RX = re.compile(r"\b(?:home|about|contact|services?|products?|pricing|faq|gallery|portfolio|blog|cart|checkout|login|menu|shop|store|team|news|offers|booking|order|terms|privacy)\s+page\b|\bpages?\s*(?:like|such as|:)\s*[^.\n]{3,80}|\b(?:\w+(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+))+\w+\s+pages\b", re.I)
OPTIONS_RX = re.compile(r"\b\d+\s*(?:-|to)\s*\d+\s+(?:options|concepts|variations|versions|revisions)\b|\b\d+\s+(?:options|concepts|variations|versions|revisions)\b", re.I)
DOD_RX = re.compile(r"\b(?:done|complete|completed|finished|accepted|approved|signed off)\s+(?:when|once|after|if)\b[^.\n]*|\b(?:acceptance criteria|success (?:means|is)|sign[- ]?off|definition of done|considered complete)\b[^.\n]*", re.I)
BUDGET_RX = re.compile(r"(?:₹|rs\.?|inr|\$|usd|€|eur)\s?\d[\d,\.]*(?:\s?(?:k|l|lakh|lakhs|thousand|million))?\b|\b\d[\d,\.]*\s?(?:rupees|dollars|usd|inr|lakh|lakhs)\b", re.I)
BUDGET_BARE_RX = re.compile(r"\bbudget\s*(?:is|of|:|=)?\s*(?:around|about|approx\.?|approximately)?\s*(?P<amt>\d[\d,]*(?:\.\d+)?(?:\s?(?:k|l|lakh|lakhs|thousand|million)\b)?)", re.I)
_FMT = r"(?:png|svg|jpe?g|webp|pdf|mp4|mov|gif|psd|eps|figma|docx?|xlsx?|csv)"
FORMAT_RX = re.compile(r"\b" + _FMT + r"\b(?:\s*(?:,|and|&|or|/)\s*" + _FMT + r"\b)*", re.I)
EVENT_DEADLINE_RX = re.compile(r"\b(?:by|before|for|around|after|until|till|during)\s+(?:the\s+)?(?:next\s+)?(?:diwali|deepavali|holi|eid|christmas|new year|pongal|onam|durga puja|dussehra|navratri|ganesh chaturthi|raksha bandhan|republic day|independence day|exams?|sale|wedding|festival season|launch event)\b", re.I)
PLATFORM_RX = re.compile(r"\b(wordpress|shopify|woocommerce|wix|squarespace|webflow|magento|react native|react|next\.?js|angular|vue|django|flask|laravel|php|node(?:\.?js)?|flutter|swift|kotlin|ios|android|aws|firebase)\b", re.I)
METHOD_RX = re.compile(r"\b(upi|google pay|gpay|phonepe|paytm|net ?banking|paypal|stripe|razorpay|cash on delivery|cod|wallets?|(?:credit |debit |atm )?cards?)\b", re.I)
PAY_CTX_RX = re.compile(r"\b(pay|paying|payment|payments|checkout|billing)\b", re.I)
RESP_OBJ_RX = re.compile(r"\b(?:photos?|images?|pictures?|text|copy|content|descriptions?|logo|videos?|details|data|timings|material|assets|files|brand|colou?rs?|fonts?|hosting|domain|script|voice|music|products?)\b", re.I)
CLIENT_RX = re.compile(r"\b(?:I|we)(?:\s+will|'ll|\s+can|\s+shall)?\s+(?:send|provide|share|supply|give|upload|handle|arrange|write|create|take care of)\s+(?P<what>[^.,;!?\n]+)", re.I)
BUILDER_RX = re.compile(r"\b(?<!can )(?<!could )(?<!would )(?<!please )(?:you|your team|u)(?:\s+will|'ll|\s+should|\s+can)?\s+(?:write|create|make|prepare|provide|take care of|handle|design|find|source)\s+(?P<what>[^.,;!?\n]+)", re.I)
OWNER_RX = re.compile(r"\b(?P<what>photos?|images?|content|text|copy|logo|videos?|product details)\s+(?:will be\s+|are\s+)?(?:from|provided by|supplied by|by)\s+(?:me|us|my side|our side|the client)\b", re.I)
INJECTION_RX = re.compile(r"ignore (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions?|prompts?|rules)|disregard .{0,30}instructions|system prompt|you are now|reveal your (?:prompt|instructions)", re.I)
HINDI_WORDS = re.compile(r"\b(mujhe|chahiye|chahie|ek|ke saath|jaldi|nahi|nahin|bhi|hai|karna|kya|aap|mera|meri|humein|kaam|banana|bhai|milna|hona|dikhna|accha|achha|ko|ka|ki|ke|se)\b", re.I)
HINDI_STRONG = re.compile(r"\b(mujhe|chahiye|chahie|jaldi|nahi|nahin|karna|banana|bhai|milna|hona|saath|dikhna)\b", re.I)
DEVANAGARI_RX = re.compile(r"[ऀ-ॿ]")
SENT_RX = re.compile(r"[^.!?\n]+[.!?]?")


def normalize_text(text):
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def _sentence_bounds(text, idx):
    for m in SENT_RX.finditer(text):
        if m.start() <= idx < m.end():
            return m.start(), m.end()
    return 0, len(text)


def _cfg(ptype):
    return CHECK.get(ptype) or CHECK["general"]


def _pt(category, state, text, span=None, key=None, value=None, label=None, question=None, example=None,
        how=None, blocking=None, conflict=None):
    p = {"key": key or category, "category": category, "label": label or category.replace("_", " ").title(),
         "value": value, "state": state, "blocking": (category in BLOCKING) if blocking is None else blocking,
         "priority": PRIORITY.get(category, 9), "why": WHY.get(category, ""),
         "question": question, "example": example, "how": how, "quote": None,
         "quote_start": None, "quote_end": None, "conflict_quote": None,
         "conflict_start": None, "conflict_end": None, "note": None}
    p["round"] = 1 if p["priority"] <= 6 else 2
    if span:
        p["quote"] = text[span[0]:span[1]]
        p["quote_start"], p["quote_end"] = span
    if conflict:
        p["conflict_quote"] = text[conflict[0]:conflict[1]]
        p["conflict_start"], p["conflict_end"] = conflict
    return p


def detect_project_type(text):
    m = NOUN_RX.search(text)
    if not m:
        return "general", None
    head = re.sub(r"\s+", " ", m.group("head").lower())
    return HEADS.get(head, "general"), m


def find_features(text, skip_span=None):
    """Return (features, exclusions). Each item: dict(key,label,span,state,hedged)."""
    feats, excl = [], []
    for key, label, rx in FEATURES:
        m = rx.search(text)
        if not m:
            continue
        s, e = m.start(), m.end()
        if skip_span and skip_span[0] <= s and e <= skip_span[1]:
            continue
        ss, se = _sentence_bounds(text, s)
        before, after = text[ss:s], text[e:se]
        nb = NEG_BEFORE_RX.search(before)
        na = NEG_AFTER_RX.match(after)
        if nb or na:
            start = ss + nb.start() if nb else s
            end = e
            tail = NEEDED_TAIL_RX.match(text[e:se])
            if tail:
                end = e + tail.end()
            if na:
                end = e + na.end()
            excl.append({"key": key, "label": label, "span": (start, end)})
            continue
        hedge = HEDGE_RX.search(text[max(ss, s - 25):s])
        feats.append({"key": key, "label": label, "span": (s, e), "hedged": bool(hedge)})
    return feats, excl


def _scope_points(text, ptype, cfg, n_features):
    """Returns list of points for scope (including one-page vs N-pages conflict)."""
    pts = []
    one = ONEPAGE_RX.search(text)
    npg = None
    for m in NPAGES_RX.finditer(text):
        raw = m.group("n").lower()
        n = int(raw) if raw.isdigit() else NUMS.get(raw, 0)
        if n > 1:
            npg = (m, n)
            break
    if one and npg:
        s1, s2 = (one.start(), one.end()), (npg[0].start(), npg[0].end())
        q = f'You mention both "{text[s1[0]:s1[1]]}" and "{text[s2[0]:s2[1]]}". Which one do you want?'
        pts.append(_pt("scope", "unclear", text, s1, label="Pages and scope", conflict=s2, question=q,
                       example="e.g. 'a single page now, more pages later'",
                       how="Two statements about the size of the site disagree"))
        return pts
    m = npg[0] if npg else (one or OPTIONS_RX.search(text) or PAGELIST_RX.search(text))
    if m:
        pts.append(_pt("scope", "confirmed", text, (m.start(), m.end()), label="Pages and scope",
                       value=m.group(0).strip(), how="Client stated the size or list of pages in these words"))
    else:
        pts.append(_pt("scope", "missing", text, label="Pages and scope", question=cfg["scope_q"],
                       example=cfg["scope_ex"], how=f"Expected for a {cfg['label'].lower()} but not mentioned"))
    return pts


class _Span:
    """Stands in for a regex match when the deliverable was found by sentence structure (extract/semantic.py)."""
    def __init__(self, span, value):
        self._s, self._e, self._v = span[0], span[1], value

    def start(self):
        return self._s

    def end(self):
        return self._e

    def group(self, _=0):
        return self._v


def analyze(text, kind="request", hint=None):
    """Analyse a message. kind='request' builds a full brief; kind='reply' only reports what the text says.

    hint: optional {'span', 'value'} for a deliverable the structural extractor found when no known project word matched."""
    text = normalize_text(text)
    reply = kind == "reply"
    notices = []
    if INJECTION_RX.search(text):
        notices.append("Instruction-like text was found in the message. It was treated as ordinary content and ignored.")
    if DEVANAGARI_RX.search(text) or len(HINDI_STRONG.findall(text)) >= 2:
        notices.append("Mixed-language text detected. Original wording is kept; please double-check the flagged points.")

    ptype, noun = detect_project_type(text)
    if noun is None and hint:
        noun = _Span(hint["span"], hint["value"])
    cfg = _cfg(ptype)
    skip = (noun.start(), noun.end()) if noun else None
    feats, excl = find_features(text, skip)
    is_project = bool(noun or feats or excl)
    if not reply and not is_project:
        return {"is_project_request": False, "project_type": "general", "points": [], "notices": notices}

    pts = []
    # ---- deliverable
    if not reply:
        if noun:
            pts.append(_pt("deliverable", "confirmed", text, (noun.start(), noun.end()), label="Project",
                           value=noun.group(0).strip(), how="Client named what they want built"))
        else:
            pts.append(_pt("deliverable", "missing", text, label="Project",
                           question="What exactly should we build or make?", example="e.g. a website for my shop",
                           how="No clear deliverable was named"))
    # ---- features and exclusions
    n_conf_feats = 0
    for f in feats:
        if f["hedged"]:
            pts.append(_pt("feature", "unclear", text, f["span"], key="feature:" + f["key"], label=f["label"], value=f["label"],
                           blocking=False, question=f"Is {f['label'].lower()} required for the first version, or optional?",
                           example="e.g. required / later", how="Wording like 'maybe' or 'later' makes this optional"))
        else:
            n_conf_feats += 1
            pts.append(_pt("feature", "confirmed", text, f["span"], key="feature:" + f["key"], label=f["label"], value=f["label"],
                           blocking=False, how="Client asked for this feature in these words"))
    for x in excl:
        pts.append(_pt("exclusion", "confirmed", text, x["span"], key="exclusion:" + x["key"], label="Not needed: " + x["label"],
                       value=x["label"], blocking=False, how="Client said this is NOT needed, so it is recorded as an exclusion"))
    fm = FORMAT_RX.search(text)
    if fm:
        fv = []
        for w in re.findall(r"[a-z]+", fm.group(0).lower()):
            w = w.upper() if w not in ("and", "or") else ""
            if w and w not in fv:
                fv.append(w)
        pts.append(_pt("feature", "confirmed", text, (fm.start(), fm.end()), key="feature:formats", label="File formats", value=", ".join(fv),
                       blocking=False, how="Client named the file formats"))
    payments_wanted = any(f["key"] == "payments" and not f["hedged"] for f in feats)
    payments_excluded = any(x["key"] == "payments" for x in excl)

    # ---- scope
    pts += _scope_points(text, ptype, cfg, n_conf_feats)

    # ---- deadline
    dm = DEADLINE_RX.search(text)
    vm = DEADLINE_VAGUE_RX.search(text)
    em = EVENT_DEADLINE_RX.search(text)
    if dm:
        pts.append(_pt("deadline", "confirmed", text, (dm.start(), dm.end()), label="Deadline",
                       value=dm.group("date").strip(), how="Client gave a concrete date or time frame"))
    elif em:
        pts.append(_pt("deadline", "unclear", text, (em.start(), em.end()), label="Deadline",
                       question=f'"{em.group(0)}" is an event, not a date. What exact date must it be live?',
                       example="e.g. 15 January 2027", how="A festival or event is not a date: it needs an exact day"))
    elif vm:
        pts.append(_pt("deadline", "unclear", text, (vm.start(), vm.end()), label="Deadline",
                       question=cfg["deadline_q"], example="e.g. 15 January 2027",
                       how=f"'{vm.group(0)}' is on the vague-terms list: it is not a date"))
    else:
        pts.append(_pt("deadline", "missing", text, label="Deadline", question=cfg["deadline_q"],
                       example="e.g. 15 January 2027", how="No date or time frame in the message"))

    # ---- design
    dsm = DESIGN_RX.search(text)
    if dsm:
        q = f'You said "{dsm.group(0)}". {cfg["design_q"]}'
        pts.append(_pt("design", "unclear", text, (dsm.start(), dsm.end()), label="Design style", question=q,
                       example=cfg["design_ex"], how=f"'{dsm.group(0)}' is subjective; it needs examples"))
    elif ptype in ("website", "app", "branding", "video", "general"):
        pts.append(_pt("design", "missing", text, label="Design style", question=cfg["design_q"], example=cfg["design_ex"],
                       how="No look or style described", blocking=False))

    # ---- payment methods
    if (payments_wanted or METHOD_RX.search(text)) and not payments_excluded:
        methods, spans = [], []
        for m in METHOD_RX.finditer(text):
            ss, se = _sentence_bounds(text, m.start())
            if re.match(r"(?:credit |debit |atm )?cards?$", m.group(0), re.I) and not PAY_CTX_RX.search(text[ss:se]):
                continue
            methods.append(m.group(0).strip().upper() if m.group(0).lower() in ("upi", "cod") else m.group(0).strip().capitalize())
            spans.append((m.start(), m.end()))
        if methods:
            seen, uniq = set(), []
            for x in methods:
                if x.lower() not in seen:
                    seen.add(x.lower())
                    uniq.append(x)
            first, last = min(s for s, _ in spans), max(e for _, e in spans)
            if last - first > 160:
                first, last = spans[0]
            pts.append(_pt("payment_methods", "confirmed", text, (first, last), label="Payment methods", value=", ".join(uniq),
                           blocking=False, how="Client named the payment methods"))
        else:
            pts.append(_pt("payment_methods", "missing", text, label="Payment methods", blocking=False,
                           question="Which payment methods should customers use?",
                           example="e.g. UPI, credit/debit card, cash on delivery",
                           how="Payments were requested but no method was named"))

    # ---- responsibilities
    spans, client_items, builder_items = [], [], []
    for m in CLIENT_RX.finditer(text):
        if RESP_OBJ_RX.search(m.group("what")):
            spans.append((m.start(), m.end()))
            client_items.append(m.group("what").strip())
    for m in BUILDER_RX.finditer(text):
        if RESP_OBJ_RX.search(m.group("what")):
            spans.append((m.start(), m.end()))
            builder_items.append(m.group("what").strip())
    for m in OWNER_RX.finditer(text):
        spans.append((m.start(), m.end()))
        client_items.append(m.group("what").strip())
    if spans:
        first, last = min(s for s, _ in spans), max(e for _, e in spans)
        if last - first > 200:
            first, last = spans[0]
        parts = []
        if client_items:
            parts.append("Client provides: " + "; ".join(client_items))
        if builder_items:
            parts.append("Builder provides: " + "; ".join(builder_items))
        pts.append(_pt("responsibilities", "confirmed", text, (first, last), label="Content and responsibilities",
                       value=" | ".join(parts), how="Client said who provides what"))
    else:
        pts.append(_pt("responsibilities", "missing", text, label="Content and responsibilities", question=cfg["resp_q"],
                       example=cfg["resp_ex"], how="No one was named as responsible for content or materials"))

    # ---- definition of done
    dod = DOD_RX.search(text)
    if dod:
        pts.append(_pt("definition_of_done", "confirmed", text, (dod.start(), dod.end()), label="Definition of done",
                       value=dod.group(0).strip(), how="Client described when the work counts as complete"))
    else:
        pts.append(_pt("definition_of_done", "missing", text, label="Definition of done", question=cfg["dod_q"],
                       example=cfg["dod_ex"], how="Nothing says how we agree the work is finished"))

    # ---- budget
    bm = BUDGET_RX.search(text) or BUDGET_BARE_RX.search(text)
    bv = BUDGET_VAGUE_RX.search(text)
    if bm:
        pts.append(_pt("budget", "confirmed", text, (bm.start(), bm.end()), label="Budget", value=(bm.groupdict().get("amt") or bm.group(0)).strip(),
                       how="Client stated an amount"))
    elif bv:
        pts.append(_pt("budget", "unclear", text, (bv.start(), bv.end()), label="Budget",
                       question=f'You said "{bv.group(0)}". What budget range do you have in mind?',
                       example="e.g. Rs 50,000 to Rs 80,000", how="Vague budget wording"))
    else:
        pts.append(_pt("budget", "missing", text, label="Budget", question="What budget range do you have in mind?",
                       example="e.g. Rs 50,000 to Rs 80,000", how="No budget mentioned"))

    # ---- platform
    if ptype in ("website", "app", "data_ai", "general"):
        pm = list(PLATFORM_RX.finditer(text))
        if pm:
            vals = []
            for m in pm:
                v = m.group(0).strip()
                v = "iOS" if v.lower() == "ios" else (v.upper() if v.lower() in ("aws", "php") else v.capitalize())
                if v not in vals:
                    vals.append(v)
            first, last = pm[0].start(), pm[-1].end()
            if last - first > 120:
                first, last = pm[0].start(), pm[0].end()
            pts.append(_pt("platform", "confirmed", text, (first, last), label="Platform", value=", ".join(vals),
                           how="Client named the platform"))
        else:
            pts.append(_pt("platform", "missing", text, label="Platform", question=cfg["platform_q"],
                           example=cfg["platform_ex"], how="No platform or technology mentioned"))

    # ---- risk phrases
    for rid, rx, qtpl, ex in RISK:
        m = rx.search(text)
        if m:
            pts.append(_pt("risk", "unclear", text, (m.start(), m.end()), key="risk:" + rid, label="Risky wording",
                           blocking=False, question=qtpl.replace("{q}", m.group(0)), example=ex,
                           how="This phrase usually hides extra work"))

    # ---- conflicts across the message
    simple = re.search(r"\b(simple|basic|small|minimal)\b", text, re.I)
    if simple and n_conf_feats >= 4:
        last_feat = [f for f in feats if not f["hedged"]][-1]
        pts.append(_pt("conflict", "unclear", text, (simple.start(), simple.end()), key="conflict:effort", label="Effort mismatch",
                       blocking=False, conflict=last_feat["span"],
                       question=f'You want it "{simple.group(0)}" but also {n_conf_feats} features. Which features are essential for version 1?',
                       example="e.g. keep login and browsing, move the rest to version 2",
                       how="A small scope was requested together with many features"))
    lowb = BUDGET_VAGUE_RX.search(text)
    if lowb and not simple and n_conf_feats >= 5:
        last_feat = [f for f in feats if not f["hedged"]][-1]
        pts.append(_pt("conflict", "unclear", text, (lowb.start(), lowb.end()), key="conflict:budget", label="Budget mismatch",
                       blocking=False, conflict=last_feat["span"],
                       question=f'You mention "{lowb.group(0)}" but also {n_conf_feats} features. Which ones come first?',
                       example="e.g. start with 3 core features", how="A low budget was requested together with many features"))

    # ---- commonly forgotten items (only for a full request)
    if not reply:
        items = list(cfg.get("forgotten", []))
        if ptype == "website" and re.search(r"\b(shop|store|shopping|e-?commerce|cart|checkout|product)s?\b", text, re.I):
            items += CHECK["ecommerce_extra"]
        lowered = text.lower()
        shown = 0
        for it in items:
            if any(k in lowered for k in it["keywords"]):
                continue
            if shown >= 6:
                break
            shown += 1
            pts.append(_pt("forgotten", "missing", text, key="forgotten:" + it["id"], label=it["label"], blocking=False,
                           question=it["question"], example=None, how=it["reason"]))

    if reply:
        pts = [p for p in pts if p["state"] != "missing" and p["category"] != "forgotten"]
    return {"is_project_request": True if not reply else bool(pts), "project_type": ptype, "points": pts, "notices": notices}


# ---------------------------------------------------------------- change detection (after approval)
ADD_RX = re.compile(r"\b(?:add|include|also need|also want|we also want|i also want|also have|can we (?:also )?have|we(?:'d| would) like|i(?:'d| would) like|would like|also include|also add|need|want|should (?:also )?have|please add|can you add|let'?s add)\b", re.I)
REMOVE_RX = re.compile(r"\b(?:remove|delete|drop|skip|cancel|no longer need|don'?t need|do not need|not needed|scrap)\b", re.I)
CHANGE_DATE_RX = re.compile(r"\b(?:move|shift|change|push|postpone|extend|bring forward|launch|deadline|live|ready|deliver)\b[^.\n]{0,40}?\b(?:(?:to|by|on|until)\s+)?(?:the\s+)?(?P<date>" + DATE + r")\b", re.I)
CHANGE_DESIGN_RX = re.compile(r"\b(?:change|make|switch|update|replace|use)\b[^.\n]{0,30}?\b(?:colou?rs?|colou?r scheme|theme|fonts?|layout|style|look)\b[^.\n]{0,25}?\b(?:to|into|as|in)\s+(?P<new>[a-z][a-z0-9 \-#/]{1,30}?)(?=$|[.,;!?\n]| and )", re.I)
GENERIC_FEATURE_RX = re.compile(r"\b(?:add|include|remove|delete|drop|also need|also want|want|need|skip)\s+(?:an?\s+|the\s+|some\s+)?(?P<what>[a-z][a-z \-]{2,40}?)(?=$|\.|,|;| and | to | for | in | on )", re.I)
CLAUSE_SPLIT = re.compile(r"[^.;\n]+")


def detect_changes(text, current):
    """Compare a post-approval message with the current brief.

    current: list of dicts with key, label, value, state. Returns proposals (nothing is applied here).
    Rule-based matching: the user must confirm every proposal.
    """
    text = normalize_text(text)
    by_key = {c["key"]: c for c in current if c["state"] != "removed"}
    proposals, seen = [], set()
    for cm in CLAUSE_SPLIT.finditer(text):
        clause_start = cm.start()
        # split further on ' and ' so "Add X and remove Y" is handled
        sub_start = clause_start
        for part in re.split(r"(\band\b|,)", cm.group(0)):
            if part in ("and", ","):
                sub_start += len(part)
                continue
            seg = part
            seg_off = sub_start
            sub_start += len(part)
            if not seg.strip():
                continue
            is_remove = bool(REMOVE_RX.search(seg)) or bool(NEG_BEFORE_RX.search(seg) and re.search(r"\bnot|no longer\b", seg, re.I))
            is_add = bool(ADD_RX.search(seg)) and not is_remove
            # clauses like "remove customer login" lose their verb after the split on ' and ': inherit
            if not (is_add or is_remove):
                prev_text = text[max(0, seg_off - 60):seg_off]
                if re.search(r"(?:add|include|also have|can we (?:also )?have|would like|we'd like|i'd like)\s*[^.;\n]*$", prev_text, re.I):
                    is_add = True
                elif re.search(r"(?:remove|delete|drop|skip)\s*[^.;\n]*$", prev_text, re.I):
                    is_remove = True
            dg = CHANGE_DESIGN_RX.search(seg)
            if dg and by_key.get("design") is not None and "design" not in seen:
                seen.add("design")
                cur = by_key["design"]
                s0, e0 = seg_off + dg.start(), seg_off + dg.end("new")
                proposals.append({"kind": "CHANGED", "key": "design", "label": "Design style",
                                  "old_value": cur.get("value") or cur.get("quote") or "(not confirmed)",
                                  "new_value": dg.group("new").strip(), "quote": text[s0:e0], "start": s0, "end": e0})
                continue
            dm = CHANGE_DATE_RX.search(seg)
            if dm:
                new = dm.group("date").strip()
                cur = by_key.get("deadline")
                if cur is not None and (cur.get("value") or "").lower() != new.lower():
                    s = seg_off + dm.start()
                    e = seg_off + dm.end()
                    proposals.append({"kind": "CHANGED", "key": "deadline", "label": "Deadline",
                                      "old_value": cur.get("value") or "(not confirmed)", "new_value": new,
                                      "quote": text[s:e], "start": s, "end": e})
                continue
            if not (is_add or is_remove):
                continue
            hit = None
            for key, label, rx in FEATURES:
                m = rx.search(seg)
                if m:
                    hit = ("feature:" + key, label, seg_off + m.start(), seg_off + m.end())
                    break
            if hit is None:
                gm = GENERIC_FEATURE_RX.search(seg)
                if gm:
                    what = gm.group("what").strip()
                    if len(what) >= 3:
                        slug = re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")
                        hit = ("feature:" + slug, what[:1].upper() + what[1:], seg_off + gm.start("what"), seg_off + gm.end("what"))
            if hit is None:
                continue
            key, label, s, e = hit
            if key in seen:
                continue
            seen.add(key)
            exists = key in by_key and by_key[key]["state"] in ("confirmed", "unclear", "usernote")
            if is_remove and exists:
                proposals.append({"kind": "REMOVED", "key": key, "label": label, "old_value": by_key[key].get("value") or label,
                                  "new_value": None, "quote": text[s:e], "start": s, "end": e})
            elif is_add and not exists:
                proposals.append({"kind": "ADDED", "key": key, "label": label, "old_value": None, "new_value": label,
                                  "quote": text[s:e], "start": s, "end": e})
    return proposals
