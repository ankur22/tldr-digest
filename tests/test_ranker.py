from datetime import datetime, timezone

from conftest import add_article
from tldr import db, ranker

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)
TS = "2026-12-08T00:00:00+00:00"


def vote(conn, aid, kind, ts=TS):
    conn.execute("INSERT INTO events(article_id,type,ts) VALUES(?,?,?)", (aid, kind, ts))
    conn.commit()


def seed_votes(conn, n_good=30, n_bad=30):
    for i in range(n_good):
        vote(conn, add_article(conn, i, "good"), "up")
    for i in range(n_bad):
        vote(conn, add_article(conn, i, "bad"), "down")


def test_cold_start_shows_everything_and_does_not_filter(conn, embedder):
    seed_votes(conn, 10, 10)  # 20 votes < gate
    new_bad = add_article(conn, 99, "bad")
    ranker.rescore(conn, embedder, NOW)
    row = db.get_article(conn, new_bad)
    assert row["bucket"] == "feed"
    assert row["reason"] == "cold-start"


def test_gate_needs_enough_votes_of_both_signs(conn, embedder):
    seed_votes(conn, 50, 2)  # plenty of votes, but only 2 negatives
    new_bad = add_article(conn, 99, "bad")
    ranker.rescore(conn, embedder, NOW)
    assert db.get_article(conn, new_bad)["bucket"] == "feed"


def test_after_gate_confident_uninteresting_is_filtered_and_good_kept(conn, embedder):
    seed_votes(conn)
    bad = [add_article(conn, 100 + i, "bad") for i in range(30)]
    good = add_article(conn, 200, "good")
    ranker.rescore(conn, embedder, NOW)
    buckets = [db.get_article(conn, a)["bucket"] for a in bad]
    assert buckets.count("filtered") >= 25  # the rest are exploration picks
    assert db.get_article(conn, good)["bucket"] == "feed"


def test_exploration_lets_some_would_be_filtered_through(conn, embedder):
    seed_votes(conn)
    bad = [add_article(conn, 100 + i, "bad") for i in range(60)]
    ranker.rescore(conn, embedder, NOW)
    reasons = [db.get_article(conn, a)["reason"] for a in bad]
    assert "explore" in reasons and "low-score" in reasons


def test_scores_are_logged_append_only(conn, embedder):
    seed_votes(conn)
    a = add_article(conn, 100, "bad")
    ranker.rescore(conn, embedder, NOW)
    ranker.rescore(conn, embedder, NOW, only_new=False)
    n = conn.execute("SELECT COUNT(*) FROM scores WHERE article_id=?", (a,)).fetchone()[0]
    assert n == 2


def test_training_weights_vote_beats_click_and_latest_vote_wins(conn):
    up = add_article(conn, 1)
    clicked = add_article(conn, 2)
    flipped = add_article(conn, 3)
    clicked_then_voted = add_article(conn, 4)
    vote(conn, up, "up")
    vote(conn, clicked, "click")
    vote(conn, clicked, "click")
    vote(conn, flipped, "up", "2026-12-07T00:00:00+00:00")
    vote(conn, flipped, "down", "2026-12-08T00:00:00+00:00")
    vote(conn, clicked_then_voted, "click")
    vote(conn, clicked_then_voted, "down")
    ids, y, w = ranker.training_set(conn, NOW)
    d = {i: (yy, ww) for i, yy, ww in zip(ids, y, w)}
    assert d[up] == (1, 1.0)
    assert d[clicked] == (1, ranker.CLICK_WEIGHT)  # one weak positive, however many clicks
    assert d[flipped][0] == 0
    assert d[clicked_then_voted] == (0, 1.0)  # explicit vote supersedes click


def test_old_signals_decay(conn):
    old = add_article(conn, 1)
    vote(conn, old, "up", "2026-06-11T00:00:00+00:00")  # ~180 days before NOW
    _, _, w = ranker.training_set(conn, NOW)
    assert 0.45 < w[0] < 0.55


def test_cleared_vote_removes_signal(conn):
    a = add_article(conn, 1)
    vote(conn, a, "up")
    vote(conn, a, "clear")
    ids, _, _ = ranker.training_set(conn, NOW)
    assert ids == []


def add_sponsored(conn, n):
    a = add_article(conn, n, "bad")
    conn.execute("UPDATE articles SET sponsored=1 WHERE id=?", (a,))
    conn.commit()
    return a


def test_sponsored_is_always_filtered_even_in_cold_start(conn, embedder):
    s = add_sponsored(conn, 1)
    ranker.rescore(conn, embedder, NOW)
    row = db.get_article(conn, s)
    assert row["bucket"] == "filtered" and row["reason"] == "sponsored"


def test_sponsored_is_never_an_exploration_pick(conn, embedder):
    seed_votes(conn)
    ids = [add_sponsored(conn, 100 + i) for i in range(40)]
    ranker.rescore(conn, embedder, NOW)
    assert {db.get_article(conn, i)["reason"] for i in ids} == {"sponsored"}


def test_sponsored_votes_do_not_train_the_model_or_open_the_gate(conn, embedder):
    for i in range(60):
        vote(conn, add_sponsored(conn, i), "down")
    ids, _, _ = ranker.training_set(conn, NOW)
    assert ids == []
    new = add_article(conn, 999, "bad")
    ranker.rescore(conn, embedder, NOW)
    assert db.get_article(conn, new)["reason"] == "cold-start"


def test_upvoting_a_sponsored_article_overrides_the_filter(conn, embedder):
    s = add_sponsored(conn, 1)
    ranker.rescore(conn, embedder, NOW)
    vote(conn, s, "up")
    assert db.get_article(conn, s)["bucket"] == "feed"
