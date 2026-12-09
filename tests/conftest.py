import os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_tmp = tempfile.mkdtemp()
os.environ["BRIEFREADY_DB"] = os.path.join(_tmp, "test.db")
os.environ.pop("GEMINI_API_KEY", None)

import pytest  # noqa: E402


@pytest.fixture()
def client():
    import db
    import app as appmod
    db.set_path(os.path.join(tempfile.mkdtemp(), "t.db"))
    db.init()
    appmod.app.config["TESTING"] = True
    return appmod.app.test_client()
