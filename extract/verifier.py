"""Quote verifier: ordinary code, no AI.

A quote is accepted only if it really appears in the message it names.
Both strings are normalised (Unicode NFKC, curly quotes -> straight, whitespace
collapsed, lowercase) and every normalised character keeps an index back into
the ORIGINAL text, so the positions we report always point at the real wording.
"""
import unicodedata

_QUOTES = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"}
MIN_QUOTE_CHARS = 3


def normalize_with_map(text, strip_punct=False):
    """Return (normalised_text, index_map); index_map[i] = index in the ORIGINAL text."""
    out, idx, prev_space = [], [], True  # start True so leading whitespace is dropped
    for i, ch in enumerate(text):
        for c0 in unicodedata.normalize("NFKC", ch):
            c0 = _QUOTES.get(c0, c0)
            for c in c0.lower():
                if c.isspace() or (strip_punct and not c.isalnum()):
                    if prev_space:
                        continue
                    c, prev_space = " ", True
                else:
                    prev_space = False
                out.append(c)
                idx.append(i)
    while out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


def verify_quote(quote, source, hint=None):
    """Return (start, end) in the ORIGINAL source (end exclusive), or None if not found."""
    if not quote or not quote.strip() or not source:
        return None
    if hint and hint[0] is not None and hint[1] is not None:
        s, e = hint
        if 0 <= s < e <= len(source) and source[s:e] == quote:
            return s, e
    for strip_punct in (False, True):  # second pass: tolerant of punctuation differences
        ns, imap = normalize_with_map(source, strip_punct)
        nq, _ = normalize_with_map(quote, strip_punct)
        if len(nq) < MIN_QUOTE_CHARS:
            continue
        pos = ns.find(nq)
        if pos != -1:
            return imap[pos], imap[pos + len(nq) - 1] + 1
    return None


def apply_verification(point, source):
    """Confirmed needs a verified quote. Otherwise downgrade to Unclear; never delete, never confirm."""
    quote = point.get("quote")
    hint = (point.get("quote_start"), point.get("quote_end"))
    span = verify_quote(quote, source, hint) if quote else None
    if span:
        point["quote_start"], point["quote_end"] = span
        point["verified"] = True
    else:
        point["verified"] = False
        point["quote_start"] = point["quote_end"] = None
        if point.get("state") == "confirmed":
            point["state"] = "unclear"
            point["note"] = "Quote could not be verified"
            point["how"] = "Downgraded: the quote was not found in the client's message"
            point.setdefault("question", "Can you confirm this point in your own words?")
    cq = point.get("conflict_quote")
    if cq:
        cspan = verify_quote(cq, source, (point.get("conflict_start"), point.get("conflict_end")))
        if cspan:
            point["conflict_start"], point["conflict_end"] = cspan
        else:
            point["conflict_quote"] = point["conflict_start"] = point["conflict_end"] = None
    return point


def verify_points(points, source):
    """Verify every point against one source text. Returns a report."""
    report = {"checked": 0, "verified": 0, "downgraded": 0}
    for p in points:
        had_quote = bool(p.get("quote"))
        was_confirmed = p.get("state") == "confirmed"
        apply_verification(p, source)
        if had_quote:
            report["checked"] += 1
            if p["verified"]:
                report["verified"] += 1
        if was_confirmed and p.get("state") != "confirmed":
            report["downgraded"] += 1
    return report
