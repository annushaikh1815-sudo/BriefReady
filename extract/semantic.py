"""Generic, grammar-driven extraction (no domain keyword lists).

The older rule engine recognises a fixed vocabulary (login, payments, booking...). That works for the
words the team thought of and misses everything else. This module reads the *sentence structure* instead:

  want / need frames      "I need a loyalty points system", "we want customers to leave tips"
  modal frames            "members should be able to freeze their plan"
  provision frames        "with a referral dashboard, order history and gift cards"
  list frames             "A, B and C" become separate items
  quantity frames         "50 products", "handle 1000 users"
  vagueness frames        "should look <adjective>", "<intensifier> <word>", "a few <noun>",
                          "like <Brand>", "as <adverb> as possible", "<verb> fast"
  hedge / negation        "maybe", "later" -> optional; "no X", "without X" -> exclusion

The only word lists used here are CLOSED-CLASS function words (determiners, pronouns, prepositions,
auxiliaries, conjunctions) and a few light verbs. Those are properties of English grammar, not of any
project domain, so a feature about dental clinics, drones or tutoring is found the same way as one about shops.

Everything produced here is still a *proposal*: each point carries the exact span it came from and goes
through the code verifier like every other point.
"""
import re

from . import rules

# ---------------------------------------------------------------- closed-class words (English grammar, not domain)
DET = {"a", "an", "the", "my", "our", "your", "their", "his", "her", "its", "this", "that", "these", "those",
       "some", "any", "all", "each", "every", "another", "other", "one", "same"}
PRON = {"i", "we", "you", "he", "she", "it", "they", "me", "us", "them", "him", "who", "which", "what", "there",
        "everything", "anything", "something", "nothing", "everyone", "anyone", "someone", "stuff", "things", "thing"}
PREP = {"for", "to", "in", "on", "at", "by", "before", "after", "until", "till", "from", "into", "onto", "over", "under",
        "about", "around", "during", "within", "without", "through", "across", "between", "via", "per", "than", "as",
        "of", "like", "with", "using", "so", "because", "when", "while", "if", "since", "unless", "whether", "then",
        "that", "which", "where", "but", "or", "and", "also", "too", "just", "only", "even", "still", "really",
        "very", "please", "kindly", "definitely", "actually", "basically", "maybe", "perhaps", "probably"}
AUX = {"is", "are", "am", "was", "were", "be", "been", "being", "do", "does", "did", "have", "has", "had", "will",
       "would", "shall", "should", "can", "could", "may", "might", "must", "ought", "not", "no", "nor", "need", "needs",
       "want", "wants", "able", "get", "got"}
DESCRIBING = {"be", "look", "feel", "seem", "sound", "load", "run", "work", "cost", "take", "last", "stay", "go", "remain",
              "become", "appear", "come", "happen", "exist"}
LIGHT_VERBS = {"make", "have", "get", "do", "give", "take", "use", "see", "show", "let", "allow", "enable", "provide",
               "offer", "create", "add", "include", "set", "put", "keep", "build"}
NOT_A_FEATURE = {"thing", "things", "stuff", "something", "anything", "everything", "it", "help", "time", "day", "days",
                 "week", "weeks", "month", "months", "year", "years", "budget", "deadline", "date", "price", "cost",
                 "money", "quote", "idea", "ideas", "way", "work", "job", "project", "business", "company", "side",
                 "thanks", "thank", "hi", "hello", "hey", "bro", "sir", "madam", "team", "people", "me", "us", "advice",
                 "later", "sooner", "more", "less", "longer", "problem", "problems", "worries", "worry", "issue", "issues", "hurry",
                 "rush", "doubt", "update", "updates", "info", "information", "details", "call", "meeting", "discussion", "chat",
                 "estimate", "proposal", "reply", "answer", "feedback", "photos", "photo", "images", "pictures",
                 "content", "text", "logo", "videos", "assets", "files"}   # client-supplied materials belong to "responsibilities"
GENERIC_HEADS = {"website", "site", "page", "pages", "feature", "features", "system", "app", "application", "online",
                 "mobile", "platform", "portal", "software", "tool", "module", "function", "functionality", "option",
                 "options", "section", "new", "simple", "basic", "good", "nice", "proper", "full", "complete"}
CLIENT_SUBJECTS = {"user", "users", "customer", "customers", "member", "members", "client", "clients", "student",
                   "students", "admin", "admins", "visitor", "visitors", "people", "patients", "patient", "staff",
                   "employees", "owner", "owners", "teachers", "parents", "drivers", "riders", "buyers", "sellers",
                   "players", "guests", "subscribers", "managers"}

TOKEN_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-/&.@+#]*[A-Za-z0-9+#]|[A-Za-z0-9]")
CLAUSE_END = ".!?;:\n"

MODAL_RX = re.compile(
    r"\b(?:should(?:\s+also)?(?:\s+be\s+able\s+to)?|must(?:\s+be\s+able\s+to)?|shall|can|could|will(?:\s+be\s+able\s+to)?|"
    r"(?:has|have|needs?|ought)\s+to(?:\s+be\s+able\s+to)?|(?:is|are)\s+able\s+to|be\s+able\s+to|able\s+to)\s+", re.I)
WANT_RX = re.compile(r"\b(?:(?:i|we)(?:\s+also)?(?:\s+really|\s+just)?\s+)?(?:want|need|require|expect|prefer|wish(?:\s+for)?|"
                     r"looking\s+for|would\s+like|'d\s+like|like\s+to\s+have|also\s+want|also\s+need)s?(?:\s+to\s+have)?\s+", re.I)
PROVIDE_RX = re.compile(r"\b(?:add(?:ing)?|includ(?:e|es|ing)|integrat(?:e|es|ing)|support(?:s|ing)?|provid(?:e|es|ing)|"
                        r"enabl(?:e|es|ing)|offer(?:s|ing)?|implement(?:s|ing)?|incorporat(?:e|es|ing)|set\s+up|"
                        r"with|plus|having|along\s+with|equipped\s+with)\s+", re.I)
AGENT_VERB_RX = re.compile(r"\b(?P<subj>" + "|".join(sorted(CLIENT_SUBJECTS, key=len, reverse=True)) + r")\s+(?:also\s+|then\s+)?(?P<verb>(?!should\b|must\b|can\b|could\b|will\b|shall\b|may\b|might\b|to\b|who\b|are\b|is\b|have\b|has\b|need\b|want\b|and\b|or\b|of\b|in\b|for\b|on\b|at\b|with\b|from\b)[a-z]{3,})\b", re.I)
NEG_TRIGGER_RX = re.compile(r"\b(?:no|without|skip|exclude|excluding|except|don'?t\s+need|do\s+not\s+need|not\s+need(?:ed)?)\s+(?:an?\s+|the\s+)?", re.I)
HINGLISH_RX = re.compile(r"((?:[A-Za-z][A-Za-z'\-]*\s+){1,4}?)(?:chahiye|chahie|chaiye|chahta hu|chahti hu)\b", re.I)
HINGLISH_WITH_RX = re.compile(r"((?:[A-Za-z][A-Za-z'\-]*\s+){1,3}?)ke\s+saath\b", re.I)
HINGLISH_FILLER = {"mujhe", "humein", "hamein", "ek", "mera", "meri", "hume", "aur", "bhi", "ka", "ki", "ke", "ko", "se"}

# vagueness frames (structure, not vocabulary)
LOOK_FRAME_RX = re.compile(
    r"\b(?:look(?:s|ing)?|feel(?:s|ing)?|seem(?:s)?|sound(?:s)?|something|make\s+it|keep\s+it|want\s+it|vibe|style\s+(?:is|should be))\s+"
    r"(?:(?:very|really|quite|super|so|too|more|extra|a\s+bit|bit|slightly)\s+)?"
    r"(?P<adj>[a-z][a-z\-]{2,})(?:\s*(?:,|and|&|or)\s*(?:(?:very|really|quite|super)\s+)?(?P<adj2>[a-z][a-z\-]{2,}))*", re.I)
INTENSIFIED_RX = re.compile(r"\b(?:very|really|super|quite|extremely|highly|ultra|so|too|bit|slightly)\s+(?P<w>[a-z][a-z\-]{2,})\b", re.I)
SUPERLATIVE_RX = re.compile(r"\b(?:best|better|world[- ]class|top[- ]notch|state[- ]of[- ]the[- ]art|cutting[- ]edge|next[- ]level|"
                            r"most\s+[a-z]{4,}|[a-z]{4,}(?:est|ier))\b", re.I)
ASAP_RX = re.compile(r"\bas\s+[a-z]+\s+as\s+(?:possible|you\s+can|we\s+can)\b|\basap\b|\bright\s+away\b|\bat\s+the\s+earliest\b|"
                     r"\b(?:in\s+a\s+)?(?:hurry|rush)\b|\bjaldi(?:\s+(?:chahiye|se))?\b|\bturant\b|\bwhenever\b|\bno\s+rush\b", re.I)
DEADLINE_INTENT_RX = re.compile(
    r"\b(?:(?:need|want|should\s+be|must\s+be|has\s+to\s+be|have\s+to\s+be|have\s+it|get\s+it|have\s+this|get\s+this|to\s+be)\s+)"
    r"(?:it\s+)?(?:(?:all\s+)?(?:completed|done|finished|ready|live|launched|delivered|working|up(?:\s+and\s+running)?|published|shipped))\b"
    r"(?P<tail>[^.!?;\n,]{0,40})", re.I)
HAS_TIME_RX = re.compile(r"\d|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight|today)\b", re.I)
QUANTIFIER_RX = re.compile(r"\b(?:some|a\s+few|few|several|many|a\s+lot\s+of|lots\s+of|multiple|various|numerous|a\s+couple\s+of|"
                           r"a\s+bunch\s+of|a\s+handful\s+of|plenty\s+of)\s+(?P<np>[a-z][a-z\-]+(?:\s+[a-z][a-z\-]+){0,2})", re.I)
BRAND_REF_RX = re.compile(r"\b(?:like|similar\s+to|same\s+as|inspired\s+by|as\s+good\s+as|just\s+like|on\s+the\s+lines\s+of|"
                          r"copy\s+of|clone\s+of)\s+(?P<brand>[a-z0-9\-]+\.(?:com|in|io|co|org)|[A-Z][\w&'\-]*(?:\s+[A-Z][\w&'\-]*){0,2})")
OPEN_END_RX = re.compile(r"\b(?:etc\.?|and\s+so\s+on|and\s+more|and\s+stuff|or\s+something|and\s+all|and\s+everything|whatever\s+else|"
                         r"things\s+like\s+that|and\s+similar)\b", re.I)
PERF_RX = re.compile(r"\b(?:load|loads|respond|responds|perform|performs|run|runs)\s+(?:very\s+|really\s+|super\s+)?(?P<adv>[a-z]{3,})\b", re.I)
CAPACITY_RX = re.compile(r"\b(?:handle|support|serve|scale\s+to|hold|process|manage|accommodate)\s+(?:up\s+to\s+|at\s+least\s+|over\s+)?(?P<n>\d[\d,]*(?:\.\d+)?\s?[kKmM]?)\s+(?P<unit>[a-z]+(?:\s+[a-z]+)?)", re.I)
QTY_RX = re.compile(r"\b(?P<n>\d[\d,]*)\s+(?P<u1>[a-z]{3,})(?:[- ](?P<u2>[a-z]{3,}))?\b", re.I)
QTY_SKIP_UNITS = {"days", "day", "weeks", "week", "months", "month", "years", "year", "hours", "hour", "minutes", "rupees",
                  "dollars", "usd", "inr", "lakh", "lakhs", "pages", "page", "screens", "screen", "options", "concepts",
                  "variations", "versions", "revisions", "percent", "people", "times", "rs", "euros", "thousand", "million",
                  "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
                  "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
                  "st", "nd", "rd", "th", "am", "pm", "of", "and", "the", "for", "in", "to", "k", "l"}
NEEDS_NUMBER_UNITS = re.compile(r"(?:ers|ors|ists|ions|ucts|ems|ages|ies|ses|ts|ds)$", re.I)

VERB_PARTICIPLE_RX = re.compile(r"(?:ed|ing)$", re.I)
STOP_ADJ = DET | PRON | PREP | AUX | {"able", "sure", "possible", "available", "needed", "required", "done", "ready", "live",
                                      "complete", "completed", "finished", "mobile", "online", "friendly", "responsive"}


# ---------------------------------------------------------------- tokens and noun phrases
def _stem(w):
    w = w.lower()
    for suf in ("ies", "ing", "ers", "es", "ed", "er", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)] + ("y" if suf == "ies" else "")
            break
    return w


def _tokens(text, a, b):
    return [(m.group(0), a + m.start(), a + m.end()) for m in TOKEN_RX.finditer(text[a:b])]


def _clause_end(text, pos):
    """End of the clause that contains pos (sentence punctuation or line break)."""
    for i in range(pos, len(text)):
        if text[i] in CLAUSE_END:
            return i
    return len(text)


def _is_function(w):
    lw = w.lower()
    return lw in DET or lw in PRON or lw in PREP or lw in AUX


def _read_np_list(text, pos, end, max_items=5):
    """Read 'NP, NP and NP' starting at pos. Returns list of (start, end) spans."""
    spans, i = [], pos
    while i < end and len(spans) < max_items:
        toks = _tokens(text, i, end)
        k = 0
        while k < len(toks) and toks[k][0].lower() in DET | {"also", "even", "some", "good", "nice"}:
            k += 1
        s = None
        e = None
        n = 0
        last_end = None
        stopped_on_verb = False
        while k < len(toks):
            w, ts, te = toks[k]
            lw = w.lower()
            if lw in PREP and lw not in ("of", "&") and lw != "and":
                break
            if lw in ("and", "or", "&"):
                break
            if lw in AUX or lw in PRON:
                stopped_on_verb = s is not None
                break
            gap = text[last_end:ts] if last_end is not None else ""
            if "," in gap or ("-" not in gap and gap.strip()):
                break
            if s is None:
                s = ts
            e = te
            last_end = te
            n += 1
            k += 1
            if n >= 6 or (te < len(text) and text[te:te + 1] in ",.;:!?"):
                break
        if s is None or (stopped_on_verb and spans):
            break      # "A, B, patients get SMS": the last piece starts a new clause
        spans.append((s, e))
        # continue a list after ',' or ' and ' / '&'
        j = e
        m = re.match(r"\s*(?:,\s*(?:and|&|or)\s+|,\s*|\s+(?:and|&|or)\s+)", text[j:end], re.I)
        if not m:
            break
        nxt = _tokens(text, j + m.end(), min(end, j + m.end() + 40))
        if not nxt or nxt[0][0].lower() in PRON | AUX | {"also", "please", "then", "make", "add", "remove", "send"} or nxt[0][0].lower() in PREP:
            break
        if len(nxt) > 1 and nxt[1][0].lower() in DET and nxt[0][0].lower() not in DET:
            break      # "and freeze their membership": a new verb phrase, not another noun
        i = j + m.end()
    return spans


def _clean_label(raw):
    words = [w for w in re.split(r"\s+", raw.strip(" ,.;:-")) if w]
    while words and words[0].lower() in DET | {"good", "nice", "proper", "some", "any", "basic", "simple", "also"}:
        words.pop(0)
    while words and words[-1].lower() in ("etc", "etc.", "too", "also"):
        words.pop()
    return " ".join(words)


def _content_words(label):
    return [w for w in re.findall(r"[A-Za-z]+", label.lower()) if w not in DET | PREP | AUX | PRON | GENERIC_HEADS]


def _acceptable_item(label):
    cw = _content_words(label)
    if not cw:
        return False
    if all(w in NOT_A_FEATURE for w in cw):
        return False
    if any(w in NOT_A_FEATURE for w in cw[:1]) and len(cw) == 1:
        return False
    if re.fullmatch(r"[\d\W]+", label):
        return False
    if re.search(rules.DATE_ONLY_RX.pattern, label, re.I) and len(cw) <= 2:
        return False
    if rules.BUDGET_RX.search(label):
        return False
    return len(label) >= 3


def _pretty(label):
    label = re.sub(r"\s+", " ", label).strip()
    return label[:1].upper() + label[1:]


# ---------------------------------------------------------------- candidates
def _candidates(text):
    """Yield dict(label, span, frame, agent) for every requirement-looking phrase."""
    cands = []

    def add(span, frame, agent=None, verb=None, verb_start=None):
        raw = text[span[0]:span[1]]
        label = _clean_label(raw)
        if not label:
            return
        s = text.find(label, span[0], span[1] + 1)
        sp = (s, s + len(label)) if s != -1 else span
        if verb and verb.lower() not in LIGHT_VERBS:
            lab = _pretty(verb.lower() + " " + label)
            if verb_start is not None:
                sp = (verb_start, sp[1])       # quote runs from the verb to the end of the object
            cands.append({"label": lab, "span": sp, "frame": frame, "agent": agent, "verb": verb, "np": label,
                          "verb_stem": _stem(verb)})
        else:
            cands.append({"label": _pretty(label), "span": sp, "frame": frame, "agent": agent, "verb": verb, "np": label})

    def after_verb(pos, end, frame, agent=None):
        """pos points at a verb. Read verb + NP list."""
        toks = _tokens(text, pos, end)
        if not toks:
            return
        k = 0
        while k < len(toks) and toks[k][0].lower() in {"also", "then", "always", "easily", "quickly", "directly", "simply", "just", "able", "to"}:
            k += 1
        if k >= len(toks):
            return
        verb, vs, ve = toks[k]
        if (verb.lower() in (PREP | AUX | PRON | DET) - {"get", "got"}) or verb.lower() in DESCRIBING:
            return
        if text[ve:ve + 1] in ",.;:!?":
            return
        spans_ = _read_np_list(text, ve, end)
        for sp in spans_:
            add(sp, frame, agent, verb, vs)
        # "... and freeze their membership": a second verb phrase joined by 'and'
        tail_from = spans_[-1][1] if spans_ else ve
        m2 = re.match(r"\s*(?:,\s*)?(?:and|&|,)\s+(?:also\s+)?(?=[a-z]{3,}\s+(?:the|a|an|my|our|your|their|his|her|its|all|any|some)\b)", text[tail_from:end], re.I)
        if m2 and frame in ("modal", "agent-to", "want-to", "agent-verb"):
            after_verb(tail_from + m2.end(), end, frame, agent)

    for clause in re.finditer(r"[^.!?;\n]+", text):
        cs, ce = clause.start(), clause.end()
        seg = text[cs:ce]
        # --- want / need
        for m in WANT_RX.finditer(seg):
            pos = cs + m.end()
            toks = _tokens(text, pos, ce)
            if not toks:
                continue
            first = toks[0][0].lower()
            if first == "to":
                after_verb(toks[0][2], ce, "want-to")
                continue
            # "customers to make payments": agent NP followed by 'to' VERB
            agent = None
            k = 0
            while k < len(toks) and toks[k][0].lower() not in ("to",) and k < 4:
                if _is_function(toks[k][0]) and toks[k][0].lower() not in DET:
                    break
                k += 1
            if k < len(toks) and toks[k][0].lower() == "to" and k >= 1 and k < 5:
                agent = text[toks[0][1]:toks[k - 1][2]]
                if _clean_label(agent).lower().split()[-1:] and _clean_label(agent).lower().split()[-1] in CLIENT_SUBJECTS | {"them", "it", "people"} \
                        or any(w.lower() in CLIENT_SUBJECTS for w in agent.split()):
                    after_verb(toks[k][2], ce, "agent-to", agent)
                    continue
            for sp in _read_np_list(text, pos, ce):
                add(sp, "want")
        # --- modal: "<subject> should be able to VERB NP"
        for m in MODAL_RX.finditer(seg):
            pos = cs + m.end()
            before = _tokens(text, max(cs, cs + m.start() - 40), cs + m.start())
            subj = before[-1][0].lower() if before else ""
            nxt = _tokens(text, pos, ce)
            if nxt and nxt[0][0].lower() in ("be", "look", "feel", "seem", "load", "run", "work", "cost", "take", "last", "stay", "go"):
                continue   # non-functional / description: handled by vagueness frames
            if subj in ("i", "we", "you", "it", "this", "that", "they") and not (subj in ("they",)):
                if subj in ("i", "we", "you"):
                    continue   # "I will send", "you can start": responsibility, not a feature
            after_verb(pos, ce, "modal", subj)
        # --- "<people> VERB <object>": "patients get SMS reminders", "admins approve posts"
        for m in AGENT_VERB_RX.finditer(seg):
            after_verb(cs + m.start("verb"), ce, "agent-verb", m.group("subj"))
        # --- negation: "no inventory tracking", "without a blog"
        for m in NEG_TRIGGER_RX.finditer(seg):
            for sp in _read_np_list(text, cs + m.end(), ce):
                add(sp, "neg")
        # --- provision: "with A, B and C" / "including X"
        for m in PROVIDE_RX.finditer(seg):
            pos = cs + m.end()
            toks = _tokens(text, pos, ce)
            if toks and toks[0][0].lower() in PRON | {"the"} and toks[0][0].lower() != "the":
                continue
            kw = m.group(0).strip().lower()
            if kw in ("with", "plus", "having", "along with", "equipped with"):
                for sp in _read_np_list(text, pos, ce):
                    add(sp, "with")
            else:
                if toks and toks[0][0].lower() in DET | {"a", "an", "some"} or True:
                    for sp in _read_np_list(text, pos, ce):
                        add(sp, "provide")
        # --- Hinglish: "<np> ke saath", "<np> chahiye"
        for rx, frame in ((HINGLISH_WITH_RX, "hinglish-with"), (HINGLISH_RX, "hinglish-want")):
            for m in rx.finditer(seg):
                words = [w for w in m.group(1).split() if w.lower() not in HINGLISH_FILLER | DET | PRON | PREP | AUX]
                if not words:
                    continue
                raw = " ".join(words)
                s = text.find(words[0], cs + m.start(), cs + m.end())
                add((s, s + len(raw)), frame)
        # --- "<modifier> <modifier> feature/system/option..." structural head nouns
        for m in re.finditer(r"\b(?P<np>(?:[A-Za-z][A-Za-z\-]+\s+){1,3}?(?:feature|features|module|section|integration|functionality|facility|system|panel|option))\b", seg, re.I):
            add((cs + m.start("np"), cs + m.end("np")), "head-noun")
    return cands


# ---------------------------------------------------------------- deliverable fallback
DELIV_RX = re.compile(r"\b(?:(?:i|we)\s+)?(?:want|need|require|looking\s+for|would\s+like|build|make|create|develop|design|set\s+up|"
                      r"get|order)(?:s|ing)?\s+(?:to\s+(?:build|make|create|develop|design|get)\s+)?(?:an?|the|my|our|some)\s+", re.I)


def find_deliverable(text):
    """Find 'what do they want built' without a project-type list: the noun phrase after a want/build verb."""
    for m in DELIV_RX.finditer(text):
        end = _clause_end(text, m.end())
        spans = _read_np_list(text, m.end(), end, max_items=1)
        if not spans:
            continue
        s, e = spans[0]
        # allow "for my dental clinic" / "to manage appointments" to complete the noun phrase
        e2 = e
        m_for = re.match(r"\s+for\s+", text[e:end], re.I)
        if m_for:
            ext = _read_np_list(text, e + m_for.end(), end, max_items=1)
            if ext:
                e2 = ext[0][1]
        else:
            m_to = re.match(r"\s+to\s+(?=[a-z]+\s)", text[e:end], re.I)
            if m_to:
                ext = _read_np_list(text, e + m_to.end(), end, max_items=1)
                if ext:
                    e2 = ext[0][1]
        label = _clean_label(text[s:e2])
        cw = _content_words(label)
        if label and cw and not all(w in NOT_A_FEATURE for w in cw) and len(label.split()) >= 1:
            # the head noun must not be a pronoun or a bare meta word
            first = label.split()[0].lower()
            if first in PRON or first in NOT_A_FEATURE and len(cw) == 1:
                continue
            ls = text.find(label, s)
            return {"span": (ls, ls + len(label)), "value": label}
    return None


# ---------------------------------------------------------------- merge into points
def _norm_set(label):
    return {_stem(w) for w in _content_words(label)}


def _overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def apply(text, points):
    """Add points found by sentence structure. Never overrides a Confirmed point; never invents a value."""
    pts = points
    existing = [p for p in pts if p.get("quote_start") is not None and p["category"] != "forgotten"]
    spans = [(p["quote_start"], p["quote_end"]) for p in existing]
    deliv = next((p for p in pts if p["category"] == "deliverable" and p.get("quote_start") is not None), None)
    deliv_set = _norm_set(deliv["quote"]) if deliv else set()
    have_sets = [_norm_set(p.get("label") or "") | _norm_set(p.get("value") or "") for p in pts
                 if p["category"] in ("feature", "exclusion")]
    added = 0

    def taken(span, label, c=None):
        if c and c.get("verb_stem"):
            known = set().union(*have_sets) if have_sets else set()
            known |= {_stem(w) for p in pts for w in re.findall(r"[A-Za-z]+", (p.get("quote") or "")) if p["category"] in ("feature", "exclusion")}
            return c["verb_stem"] in known or any(_overlaps(span, s) and s[0] >= span[0] and s[1] <= span[1] and False for s in spans) \
                or any(s == span for s in spans)
        if any(_overlaps(span, s) for s in spans):
            return True
        ns = _norm_set(label)
        if not ns:
            return True
        if deliv_set and ns <= deliv_set:
            return True
        return any(ns & hs and (len(ns & hs) >= min(len(ns), len(hs)) or len(ns & hs) >= 2 or len(ns) == 1 or len(hs) == 1) for hs in have_sets)

    seen_labels = set()
    for c in _candidates(text):
        if added >= 8:
            break
        label, span = c["label"], c["span"]
        if span[0] is None or span[0] < 0 or not _acceptable_item(c["np"]):
            continue
        key = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
        if key in seen_labels or taken(span, label, c):
            continue
        # neighbouring words decide: excluded, optional, or a plain requirement
        ss = max(text.rfind(".", 0, span[0]), text.rfind("\n", 0, span[0]), text.rfind("!", 0, span[0]), text.rfind("?", 0, span[0])) + 1
        se = len(text)
        for ch in ".!?\n":
            i = text.find(ch, span[1])
            if i != -1:
                se = min(se, i)
        nb = rules.NEG_BEFORE_RX.search(text[ss:span[0]])
        na = rules.NEG_AFTER_RX.match(text[span[1]:se])
        hedge = rules.HEDGE_RX.search(text[max(ss, span[0] - 28):span[0]]) or rules.HEDGE_RX.search(text[span[1]:min(se, span[1] + 20)])
        seen_labels.add(key)
        if nb or na:
            start = ss + nb.start() if nb else span[0]
            end = span[1] + (na.end() if na else 0)
            p = rules._pt("exclusion", "confirmed", text, (start, end), key="exclusion:" + key, label="Not needed: " + label,
                          value=label, blocking=False, how="Client said this is NOT needed (read from sentence structure)")
        elif hedge:
            p = rules._pt("feature", "unclear", text, span, key="feature:" + key, label=label, value=label, blocking=False,
                          question=f"Is {label.lower()} required for the first version, or optional?",
                          example="e.g. required / later", how="Wording like 'maybe' or 'later' makes this optional")
        else:
            frame = {"want": "after 'want/need'", "want-to": "after 'want to'", "agent-to": "a person who should be able to do it",
                     "modal": "after 'should/can/must'", "with": "listed after 'with'", "provide": "listed after 'add/include/support'",
                     "head-noun": "named as a feature or system", "hinglish-want": "mixed-language 'chahiye' frame",
                     "hinglish-with": "mixed-language 'ke saath' frame"}.get(c["frame"], "sentence structure")
            p = rules._pt("feature", "confirmed", text, span, key="feature:" + key, label=label, value=label, blocking=False,
                          how=f"Found by sentence structure: {frame}")
        p["source"] = "semantic"
        pts.append(p)
        spans.append(span)
        have_sets.append(_norm_set(label))
        added += 1

    _vagueness(text, pts, spans)
    _quantities(text, pts, spans)
    return pts


def _vagueness(text, pts, spans):
    def cat(c):
        return [p for p in pts if p["category"] == c]

    def free(s, e):
        riskish = [(p["quote_start"], p["quote_end"]) for p in pts
                   if p["category"] in ("risk", "design", "deadline") and p.get("quote_start") is not None]
        return not any(_overlaps((s, e), sp) for sp in riskish)

    def add_risk(key, s, e, q, ex, how):
        if any(p["key"] == key for p in pts) or not free(s, e):
            return False
        p = rules._pt("risk", "unclear", text, (s, e), key=key, label="Risky wording", blocking=False, question=q, example=ex, how=how)
        p["source"] = "semantic"
        pts.append(p)
        spans.append((s, e))
        return True

    # design: "should look <adj>", "something <adj> and <adj>"
    design = cat("design")
    if not design or all(p["state"] == "missing" for p in design):
        for m in LOOK_FRAME_RX.finditer(text):
            words = [g for g in (m.group("adj"), m.group("adj2")) if g]
            words = [w for w in words if w.lower() not in STOP_ADJ and not VERB_PARTICIPLE_RX.search(w)]
            if not words:
                continue
            s, e = m.start(), m.end()
            q = f'You said "{text[s:e]}". Which example websites, apps or designs show what you mean?'
            p = rules._pt("design", "unclear", text, (s, e), label="Design style", question=q,
                          example="e.g. send 2 or 3 links you like", how=f"'{words[0]}' is subjective; found by sentence structure, not a word list",
                          blocking=False)
            p["source"] = "semantic"
            pts[:] = [x for x in pts if not (x["category"] == "design" and x["state"] == "missing")]
            pts.append(p)
            spans.append((s, e))
            break
    # intensifiers and superlatives (very X, best, world-class)
    for m in INTENSIFIED_RX.finditer(text):
        w = m.group("w").lower()
        if w in STOP_ADJ or VERB_PARTICIPLE_RX.search(w) or HAS_TIME_RX.search(w):
            continue
        add_risk("risk:intens-" + w, m.start(), m.end(), f'What does "{m.group(0)}" mean in practice? How would you test that it is achieved?',
                 "e.g. a measurable target or a reference example", "Intensifiers hide a missing measurable target")
    for m in SUPERLATIVE_RX.finditer(text):
        w = m.group(0)
        if w.lower() in ("greater", "later", "earlier", "tester", "customer", "teacher", "designer", "manager", "order", "number", "answer", "member", "after", "water", "other", "another", "better than", "never"):
            continue
        if re.search(r"(?:ier|est)$", w, re.I) and len(w) < 7:
            continue
        add_risk("risk:superl-" + re.sub(r"\W+", "", w.lower()), m.start(), m.end(), f'"{w}" compared to what? What would you accept as good enough?',
                 "e.g. 'as fast as example.com'", "Comparatives and superlatives have no finish line")
    # open-ended lists and brand references
    for m in OPEN_END_RX.finditer(text):
        add_risk("risk:open-" + re.sub(r"\W+", "", m.group(0).lower()), m.start(), m.end(), f'You wrote "{m.group(0)}". Please list every item that is included.',
                 "e.g. exactly these 5 items", "An open-ended list means unlimited scope")
    for m in BRAND_REF_RX.finditer(text):
        add_risk("risk:ref-" + re.sub(r"\W+", "", m.group("brand").lower()), m.start(), m.end(),
                 f'You mentioned "{m.group(0)}". Which exact parts of {m.group("brand")} do you want us to match, and which not?',
                 "e.g. the checkout flow, but not the recommendation engine", "A brand reference hides a very large scope")
    for m in QUANTIFIER_RX.finditer(text):
        np_ = m.group("np")
        first = np_.split()[0].lower()
        if first in PREP | PRON | AUX | DET:
            continue
        add_risk("risk:qty-" + re.sub(r"\W+", "", first), m.start(), m.end(), f'You wrote "{m.group(0)}". How many exactly?',
                 "e.g. 12", "Quantities without a number cannot be priced")
    # performance claims: "should load fast"
    for m in PERF_RX.finditer(text):
        w = m.group("adv").lower()
        if w in PREP | DET | PRON | AUX | {"smoothly_never"} or HAS_TIME_RX.search(w):
            continue
        add_risk("risk:perf-" + w, m.start(), m.end(), f'What does "{m.group(0)}" mean in numbers (for example seconds, or number of users)?',
                 "e.g. page opens in under 3 seconds", "Performance words need a measurable target")

    # deadline wording without a date
    dl = cat("deadline")
    if not dl or all(p["state"] == "missing" for p in dl):
        for rx in (ASAP_RX, DEADLINE_INTENT_RX):
            m = rx.search(text)
            if m and not HAS_TIME_RX.search(m.group(0)):
                p = rules._pt("deadline", "unclear", text, (m.start(), m.end()), label="Deadline",
                              question="What exact date must it be finished?", example="e.g. 15 January 2027",
                              how="Urgent or completion wording without a date (found by sentence structure)")
                p["source"] = "semantic"
                pts[:] = [x for x in pts if x["category"] != "deadline"]
                pts.append(p)
                spans.append((m.start(), m.end()))
                break


def _quantities(text, pts, spans):
    seen = {p["key"] for p in pts}

    def free(s, e):
        return not any(_overlaps((s, e), sp) for sp in spans)

    for m in CAPACITY_RX.finditer(text):
        label = f"Capacity: {m.group('n').strip()} {m.group('unit').strip()}"
        key = "feature:cap-" + re.sub(r"[^a-z0-9]+", "-", m.group("unit").lower()).strip("-")
        if key in seen or not free(m.start(), m.end()):
            continue
        p = rules._pt("feature", "confirmed", text, (m.start(), m.end()), key=key, label=label, value=label, blocking=False,
                      how="A measurable capacity target stated by the client")
        p["source"] = "semantic"
        pts.append(p)
        spans.append((m.start(), m.end()))
        seen.add(key)
    n_added = 0
    for m in QTY_RX.finditer(text):
        s0 = m.start()
        before = text[max(0, s0 - 12):s0]
        if re.search(r"(?:rs\.?|₹|\$|€|inr|usd|budget)\s*$", before, re.I):
            continue
        # prefer "10 blog posts" (two words) only when the second word is a plural noun; else the single word
        options = []
        if m.group("u2") and NEEDS_NUMBER_UNITS.search(m.group("u2")) and m.group("u2").lower() not in QTY_SKIP_UNITS | PREP | DET | PRON | AUX:
            options.append((m.group("u1") + " " + m.group("u2"), m.end()))
        options.append((m.group("u1"), m.end("u1")))
        for unit, e in options:
            unit = unit.lower()
            words = unit.split()
            if words[-1] in QTY_SKIP_UNITS or words[0] in QTY_SKIP_UNITS or words[-1] in PREP | DET | PRON | AUX:
                continue
            if re.match(r"\s*(?:k|l|lakh|%)", text[e:e + 6], re.I) or not NEEDS_NUMBER_UNITS.search(words[-1]):
                continue
            if not free(s0, e):
                continue
            label = f"Quantity: {m.group('n')} {unit}"
            key = "feature:qty-" + re.sub(r"[^a-z0-9]+", "-", unit).strip("-")
            if key in seen:
                break
            p = rules._pt("feature", "confirmed", text, (s0, e), key=key, label=label, value=label, blocking=False,
                          how="A number the client attached to things we must deliver")
            p["source"] = "semantic"
            pts.append(p)
            spans.append((s0, e))
            seen.add(key)
            n_added += 1
            break
        if n_added >= 3:
            break
