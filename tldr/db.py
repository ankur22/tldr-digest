import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path(os.environ.get("TLDR_DB", Path(__file__).resolve().parent.parent / "data" / "tldr.sqlite"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles(
  id INTEGER PRIMARY KEY, canonical_url TEXT UNIQUE NOT NULL, url TEXT NOT NULL,
  title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '', read_minutes INTEGER,
  section TEXT, edition TEXT, first_seen TEXT NOT NULL, embedding BLOB,
  sponsored INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS emails(message_id TEXT PRIMARY KEY, ingested_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sightings(
  article_id INTEGER NOT NULL, message_id TEXT NOT NULL, edition TEXT,
  UNIQUE(article_id, message_id));
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, article_id INTEGER NOT NULL,
  type TEXT NOT NULL CHECK(type IN ('up','down','clear','click')), ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_article ON events(article_id);
CREATE TABLE IF NOT EXISTS scores(
  id INTEGER PRIMARY KEY, article_id INTEGER NOT NULL, p REAL, bucket TEXT NOT NULL,
  reason TEXT NOT NULL, n_votes INTEGER NOT NULL, scored_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS scores_article ON scores(article_id);
"""

_SELECT = """
SELECT a.id, a.url, a.title, a.summary, a.read_minutes, a.section, a.edition, a.first_seen, a.sponsored,
       s.p, s.reason,
       (SELECT type FROM events e WHERE e.article_id=a.id AND e.type IN ('up','down','clear')
         ORDER BY e.id DESC LIMIT 1) AS last_vote,
       (SELECT COUNT(*) FROM sightings x WHERE x.article_id=a.id) AS sightings,
       s.bucket AS model_bucket
FROM articles a LEFT JOIN scores s ON s.id=(SELECT MAX(id) FROM scores WHERE article_id=a.id)
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(path=DEFAULT_PATH) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(articles)")}
    if "sponsored" not in cols:  # migrate databases created before sponsored handling
        conn.execute("ALTER TABLE articles ADD COLUMN sponsored INTEGER NOT NULL DEFAULT 0")
        conn.commit()
    return conn


def _decorate(row: sqlite3.Row) -> dict:
    d = dict(row)
    vote = d.pop("last_vote")
    d["vote"] = vote if vote in ("up", "down") else None
    model_bucket = d.pop("model_bucket") or "feed"
    d["bucket"] = {"up": "feed", "down": "filtered"}.get(d["vote"], model_bucket)
    return d


def get_article(conn, article_id: int) -> dict | None:
    row = conn.execute(_SELECT + " WHERE a.id=?", (article_id,)).fetchone()
    return _decorate(row) if row else None


def list_editions(conn) -> list[str]:
    """Edition dates that have articles, newest first."""
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT edition FROM articles WHERE edition IS NOT NULL ORDER BY edition DESC")]


def list_articles(conn, bucket: str, edition: str | None = None) -> list[dict]:
    rows = conn.execute(_SELECT + " ORDER BY a.edition DESC, a.id ASC").fetchall()
    return [d for d in map(_decorate, rows)
            if d["bucket"] == bucket and (edition is None or d["edition"] == edition)]


def record_event(conn, article_id: int, kind: str, ts: str | None = None) -> None:
    conn.execute("INSERT INTO events(article_id,type,ts) VALUES(?,?,?)", (article_id, kind, ts or now_iso()))
    conn.commit()
