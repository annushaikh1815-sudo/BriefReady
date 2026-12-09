"""SQLite helpers. A connection is opened per call (safe with Flask), WAL mode, parameterised queries only."""
import contextlib
import datetime
import os
import sqlite3

BASE = os.path.dirname(os.path.abspath(__file__))
_path = os.environ.get("BRIEFREADY_DB") or os.path.join(BASE, "briefready.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, project_type TEXT, mode TEXT,
  notices_json TEXT, is_demo INTEGER DEFAULT 0, created_at TEXT, approved_at TEXT,
  current_version INTEGER DEFAULT 0, analysis_ms INTEGER DEFAULT 0, report_json TEXT, owner TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, type TEXT, text TEXT, label TEXT,
  received_at TEXT, diff_json TEXT);
CREATE TABLE IF NOT EXISTS requirements(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, key TEXT, category TEXT, label TEXT,
  value TEXT, state TEXT, blocking INTEGER, priority INTEGER, round INTEGER, question TEXT,
  example TEXT, why TEXT, how TEXT, quote TEXT, quote_start INTEGER, quote_end INTEGER,
  message_id INTEGER, conflict_quote TEXT, conflict_start INTEGER, conflict_end INTEGER,
  verified INTEGER DEFAULT 0, note TEXT, user_note INTEGER DEFAULT 0, source TEXT);
CREATE TABLE IF NOT EXISTS evidence(
  id INTEGER PRIMARY KEY AUTOINCREMENT, requirement_id INTEGER, message_id INTEGER, quote TEXT,
  start INTEGER, end INTEGER, verified INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, requirement_id INTEGER,
  old_value TEXT, new_value TEXT, old_state TEXT, new_state TEXT, old_quote TEXT, new_quote TEXT,
  message_id INTEGER, changed_at TEXT, changed_by TEXT, prev_json TEXT, undone INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, number INTEGER, approved_at TEXT,
  snapshot_json TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS changes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, message_id INTEGER, kind TEXT, key TEXT,
  label TEXT, old_value TEXT, new_value TEXT, quote TEXT, quote_start INTEGER, quote_end INTEGER,
  status TEXT DEFAULT 'pending', created_at TEXT, requirement_id INTEGER);
CREATE TABLE IF NOT EXISTS share_links(
  token TEXT PRIMARY KEY, project_id INTEGER, created_at TEXT, revoked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, rating INTEGER, useful INTEGER,
  missed TEXT, role TEXT, quote_ok INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS metrics(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, event TEXT, value REAL, created_at TEXT);
CREATE TABLE IF NOT EXISTS approval_links(
  token TEXT PRIMARY KEY, project_id INTEGER, created_at TEXT, revoked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS signoffs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, version INTEGER, name TEXT, agreed_at TEXT, fingerprint TEXT);
"""


def set_path(p):
    global _path
    _path = p


def get_path():
    return _path


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def connect():
    c = sqlite3.connect(_path, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init():
    with contextlib.closing(connect()) as c:
        c.executescript(SCHEMA)
        cols = [r[1] for r in c.execute("PRAGMA table_info(projects)").fetchall()]
        if "owner" not in cols:  # upgrade a database created by an older version
            c.execute("ALTER TABLE projects ADD COLUMN owner TEXT")
        c.commit()


@contextlib.contextmanager
def tx():
    c = connect()
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def q(sql, args=()):
    with contextlib.closing(connect()) as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def ex(sql, args=()):
    with tx() as c:
        return c.execute(sql, args).lastrowid
