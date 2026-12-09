"""Check a DEPLOYED BriefReady and print evidence.   Usage: python scripts/smoke_deployed.py https://your-app.onrender.com
Needs only the standard library. Free hosts sleep, so the first call can take up to a minute."""
import json
import sys
import time
import urllib.request

base = (sys.argv[1] if len(sys.argv) > 1 else "").rstrip("/")
if not base.startswith("http"):
    sys.exit("Usage: python scripts/smoke_deployed.py https://your-app-url")


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.status, json.loads(r.read().decode())


fails = []
for name, fn in [
    ("/health responds", lambda: call("/health")[1].get("ok") is True),
    ("home page loads", lambda: urllib.request.urlopen(base + "/", timeout=90).status == 200),
    ("verifier test: invented quote rejected", lambda: (lambda d: d["passed"] and d["results"][0]["result"] != "confirmed")(call("/api/verifier-demo", {})[1])),
    ("analysis works", lambda: call("/api/analyze", {"text": "I want a website for my bakery with online orders, ready by 1 March.", "use_ai": False})[1].get("ok") is True),
]:
    try:
        ok = bool(fn())
    except Exception as e:
        ok = False
        print("   error:", type(e).__name__, e)
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)
print("\n" + time.strftime("Checked %Y-%m-%d %H:%M UTC", time.gmtime()) + f"  {base}")
sys.exit(1 if fails else 0)
