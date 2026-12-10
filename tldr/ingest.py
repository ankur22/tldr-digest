from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx

from . import db
from .dedupe import canonical_url, is_same_title
from .parse import parse_email

REDIRECT_HOSTS = {"links.tldrnewsletter.com", "tracking.tldrnewsletter.com", "tldr.tech"}
TITLE_DEDUPE_WINDOW = timedelta(days=7)


def resolve_redirects(url: str) -> str:
    """Follow TLDR short links to the real article URL; keep the input URL on any failure."""
    if urlsplit(url).netloc.lower() not in REDIRECT_HOSTS:
        return url
    try:
        with httpx.Client(follow_redirects=True, timeout=10, headers={"User-Agent": "Mozilla/5.0"}) as c:
            with c.stream("GET", url) as r:
                return str(r.url)
    except httpx.HTTPError:
        return url


def ingest_text(conn, message_id: str, text: str, resolver=resolve_redirects, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    stats = {"parsed": 0, "new": 0, "duplicates": 0, "skipped_email": False}
    if conn.execute("SELECT 1 FROM emails WHERE message_id=?", (message_id,)).fetchone():
        stats["skipped_email"] = True
        return stats
    since = (now - TITLE_DEDUPE_WINDOW).isoformat()
    recent = [(r["id"], r["title"]) for r in conn.execute("SELECT id, title FROM articles WHERE first_seen>=?", (since,))]
    items = parse_email(text)
    stats["parsed"] = len(items)
    if not items:  # unknown layout: leave no trace so it is retried once the parser is fixed
        return stats
    for item in items:
        cu = canonical_url(resolver(item.url))
        edition = item.edition or now.date().isoformat()
        row = conn.execute("SELECT id FROM articles WHERE canonical_url=?", (cu,)).fetchone()
        article_id = row["id"] if row else next((i for i, t in recent if is_same_title(t, item.title)), None)
        if article_id is None:
            cur = conn.execute(
                "INSERT INTO articles(canonical_url,url,title,summary,read_minutes,section,edition,first_seen,sponsored)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (cu, cu, item.title, item.summary, item.read_minutes, item.section, edition, now.isoformat(), int(item.sponsored)),
            )
            article_id = cur.lastrowid
            recent.append((article_id, item.title))
            stats["new"] += 1
        else:
            stats["duplicates"] += 1
        conn.execute("INSERT OR IGNORE INTO sightings(article_id,message_id,edition) VALUES(?,?,?)",
                     (article_id, message_id, edition))
    conn.execute("INSERT INTO emails(message_id,ingested_at) VALUES(?,?)", (message_id, now.isoformat()))
    conn.commit()
    return stats
