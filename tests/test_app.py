import pytest
from fastapi.testclient import TestClient

from conftest import add_article
from tldr import app as app_module, db


@pytest.fixture
def client(conn):
    return TestClient(app_module.create_app(conn), base_url="http://127.0.0.1:8765")


def test_feed_lists_articles_and_filtered_tab_is_separate(client, conn):
    a = add_article(conn, 1)
    conn.execute("INSERT INTO scores(article_id,p,bucket,reason,n_votes,scored_at) VALUES(?,?,?,?,?,?)",
                 (a, 0.01, "filtered", "low-score", 99, "2026-12-08"))
    b = add_article(conn, 2)
    conn.commit()
    assert "good article 2" in client.get("/").text
    assert "good article 1" not in client.get("/").text
    assert "good article 1" in client.get("/filtered").text


def test_vote_moves_article_between_tabs(client, conn):
    a = add_article(conn, 1)
    assert client.post("/api/vote", json={"article_id": a, "vote": "down"}).status_code == 200
    assert "good article 1" in client.get("/filtered").text
    client.post("/api/vote", json={"article_id": a, "vote": "up"})
    assert "good article 1" in client.get("/").text
    client.post("/api/vote", json={"article_id": a, "vote": "clear"})
    assert db.get_article(conn, a)["vote"] is None


def test_invalid_vote_rejected(client, conn):
    a = add_article(conn, 1)
    assert client.post("/api/vote", json={"article_id": a, "vote": "click"}).status_code == 422
    assert client.post("/api/vote", json={"article_id": 9999, "vote": "up"}).status_code == 404


def test_click_redirects_and_records_event(client, conn):
    a = add_article(conn, 1)
    r = client.get(f"/go/{a}", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "https://x.test/good1"
    assert conn.execute("SELECT type FROM events WHERE article_id=?", (a,)).fetchone()[0] == "click"


def test_rejects_foreign_host_header(conn):
    c = TestClient(app_module.create_app(conn), base_url="http://evil.example.com")
    assert c.get("/").status_code == 400


def test_sponsored_articles_show_in_filtered_tab_with_label(client, conn):
    a = add_article(conn, 1)
    conn.execute("UPDATE articles SET sponsored=1 WHERE id=?", (a,))
    conn.execute("INSERT INTO scores(article_id,p,bucket,reason,n_votes,scored_at) VALUES(?,?,?,?,?,?)",
                 (a, None, "filtered", "sponsored", 0, "2026-12-08"))
    conn.commit()
    assert "good article 1" not in client.get("/").text
    page = client.get("/filtered").text
    assert "good article 1" in page and "Sponsored" in page


def test_articles_are_grouped_under_email_section_headings_in_email_order(client, conn):
    ids = [add_article(conn, i) for i in (1, 2, 3)]
    for aid, section in zip(ids, ["Big Tech & Startups", "Big Tech & Startups", "Quick Links"]):
        conn.execute("UPDATE articles SET section=?, edition='2026-12-08' WHERE id=?", (section, aid))
    conn.commit()
    html = client.get("/").text
    assert html.count("Big Tech &amp; Startups") == 1
    order = [html.index(s) for s in
             ["Big Tech &amp; Startups", "good article 1", "good article 2", "Quick Links", "good article 3"]]
    assert order == sorted(order)


def two_days(conn):
    old = add_article(conn, 1, edition="2026-12-08")
    new = add_article(conn, 2, edition="2026-12-09")
    return old, new


def test_home_shows_only_the_latest_day(client, conn):
    two_days(conn)
    html = client.get("/").text
    assert "good article 2" in html and "good article 1" not in html
    assert "Wednesday 9 December 2026" in html


def test_day_page_shows_that_day_and_links_to_neighbours(client, conn):
    two_days(conn)
    older = client.get("/day/2026-12-08").text
    assert "good article 1" in older and "good article 2" not in older
    assert 'href="/day/2026-12-09"' in older and 'href="/day/2026-12-07"' not in older
    newest = client.get("/day/2026-12-09").text
    assert 'href="/day/2026-12-08"' in newest  # previous day


def test_filtered_tab_is_per_day(client, conn):
    old, new = two_days(conn)
    client.post("/api/vote", json={"article_id": old, "vote": "down"})
    client.post("/api/vote", json={"article_id": new, "vote": "down"})
    assert "good article 1" in client.get("/day/2026-12-08/filtered").text
    assert "good article 2" not in client.get("/day/2026-12-08/filtered").text
    assert "good article 2" in client.get("/filtered").text  # latest day


def test_unknown_or_malformed_day_is_404(client, conn):
    two_days(conn)
    assert client.get("/day/2026-01-01").status_code == 404
    assert client.get("/day/not-a-date").status_code == 404


def test_empty_database_renders(client):
    assert client.get("/").status_code == 200


def test_favicon_is_served_and_linked(client):
    r = client.get("/favicon.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg">' in client.get("/").text
