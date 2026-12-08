import numpy as np
import pytest

from tldr import db


class FakeEmbedder:
    """Maps article text to a fixed 2-d vector: 'good' -> (1,0), 'bad' -> (0,1)."""

    def embed(self, texts):
        return np.array([[1.0, 0.0] if "good" in t else [0.0, 1.0] for t in texts], dtype=np.float32)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    yield c
    c.close()


@pytest.fixture
def embedder():
    return FakeEmbedder()


def add_article(conn, n, kind="good", first_seen="2026-12-01T00:00:00+00:00", edition="2026-12-08"):
    cur = conn.execute(
        "INSERT INTO articles(canonical_url,url,title,summary,first_seen,edition) VALUES(?,?,?,?,?,?)",
        (f"https://x.test/{kind}{n}", f"https://x.test/{kind}{n}", f"{kind} article {n}", "", first_seen, edition),
    )
    conn.commit()
    return cur.lastrowid
