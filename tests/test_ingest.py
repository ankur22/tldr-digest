from pathlib import Path

from tldr import db, ingest

FIXTURE = (Path(__file__).parent / "fixtures" / "tldr_2026-12-08.txt").read_text()
identity = lambda u: u  # no network in tests


def count(conn):
    return conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]


def test_ingest_stores_articles_once_per_message(conn):
    assert ingest.ingest_text(conn, "m1", FIXTURE, identity)["new"] == 8
    assert count(conn) == 8
    assert ingest.ingest_text(conn, "m1", FIXTURE, identity)["skipped_email"] is True
    assert count(conn) == 8


def test_same_story_in_second_edition_is_deduped_by_url(conn):
    ingest.ingest_text(conn, "m1", FIXTURE, identity)
    stats = ingest.ingest_text(conn, "m2", FIXTURE.replace("2026-12-08", "2026-12-09"), identity)
    assert stats["new"] == 0 and stats["duplicates"] == 8
    assert conn.execute("SELECT COUNT(*) FROM sightings").fetchone()[0] == 16


def test_same_story_different_url_is_deduped_by_title(conn):
    ingest.ingest_text(conn, "m1", FIXTURE, identity)
    other = FIXTURE.replace("www.wsj.com%2Flivecoverage", "mirror.example.com%2Fcopy")
    stats = ingest.ingest_text(conn, "m2", other, identity)
    assert stats["new"] == 0


def test_resolver_is_applied_before_canonicalising(conn):
    resolved = lambda u: "https://real.example.com/a" if "links.tldrnewsletter.com" in u else u
    ingest.ingest_text(conn, "m1", FIXTURE, resolved)
    row = conn.execute("SELECT canonical_url FROM articles WHERE title LIKE 'The State of Agentic%'").fetchone()
    assert row[0] == "https://real.example.com/a"


def test_email_without_edition_line_falls_back_to_ingest_date(conn):
    from datetime import datetime, timezone
    text = FIXTURE.replace("*TLDR 2026-12-08*", "*TLDR*")
    ingest.ingest_text(conn, "m1", text, identity, now=datetime(2026, 12, 10, tzinfo=timezone.utc))
    editions = {r[0] for r in conn.execute("SELECT edition FROM articles")}
    assert editions == {"2026-12-10"}


def test_email_that_yields_no_articles_is_not_recorded_so_it_can_be_retried(conn):
    stats = ingest.ingest_text(conn, "m9", "nothing parseable here", identity)
    assert stats["parsed"] == 0 and stats["new"] == 0
    assert conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0] == 0
    assert ingest.ingest_text(conn, "m9", FIXTURE, identity)["new"] == 8  # fixed parser, same id
