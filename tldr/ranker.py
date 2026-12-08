"""Learns interests from votes (strong) and clicks (weak). Never filters until enough votes exist."""

import zlib
from datetime import datetime, timezone

import numpy as np
from sklearn.linear_model import LogisticRegression

from . import db

CLICK_WEIGHT = 0.2
HALF_LIFE_DAYS = 180
MIN_VOTES = 50
MIN_PER_CLASS = 15
FILTER_BELOW = 0.15  # p(interested) under this goes to Filtered...
EXPLORE_EVERY = 10  # ...except ~1 in 10, which stays in the Feed as an exploration pick


class FastEmbedder:
    """Local ONNX embeddings (downloads the model on first use)."""

    def __init__(self, model: str = "BAAI/bge-small-en-v1.5"):
        self._model_name = model
        self._model = None

    def embed(self, texts):
        if self._model is None:
            from fastembed import TextEmbedding
            self._model = TextEmbedding(self._model_name)
        return np.array(list(self._model.embed(texts)), dtype=np.float32)


def _decay(ts: str, now: datetime) -> float:
    age = max((now - datetime.fromisoformat(ts)).total_seconds() / 86400, 0)
    return 0.5 ** (age / HALF_LIFE_DAYS)


def training_set(conn, now: datetime):
    """Return (article_ids, labels, weights). Latest up/down wins; clicks are weak positives."""
    state = {}
    for r in conn.execute(
        "SELECT article_id, type, ts FROM events"
        " WHERE article_id NOT IN (SELECT id FROM articles WHERE sponsored=1) ORDER BY id"
    ):
        s = state.setdefault(r["article_id"], {"vote": None, "click": None})
        if r["type"] == "click":
            s["click"] = r["ts"]
        else:
            s["vote"] = (r["type"], r["ts"]) if r["type"] in ("up", "down") else None
    ids, y, w = [], [], []
    for aid, s in state.items():
        if s["vote"]:
            kind, ts = s["vote"]
            ids.append(aid); y.append(1 if kind == "up" else 0); w.append(_decay(ts, now))
        elif s["click"]:
            ids.append(aid); y.append(1); w.append(CLICK_WEIGHT * _decay(s["click"], now))
    return ids, y, w


def _vote_counts(conn) -> tuple[int, int]:
    rows = conn.execute(
        """SELECT type, COUNT(*) FROM events e WHERE type IN ('up','down')
           AND article_id NOT IN (SELECT id FROM articles WHERE sponsored=1)
           AND id=(SELECT MAX(id) FROM events WHERE article_id=e.article_id AND type IN ('up','down','clear'))
           GROUP BY type"""
    ).fetchall()
    c = {r[0]: r[1] for r in rows}
    return c.get("up", 0), c.get("down", 0)


def _ensure_embeddings(conn, embedder) -> None:
    rows = conn.execute("SELECT id, title, summary FROM articles WHERE embedding IS NULL").fetchall()
    if not rows:
        return
    vecs = embedder.embed([f"{r['title']}. {r['summary']}" for r in rows])
    for r, v in zip(rows, vecs):
        conn.execute("UPDATE articles SET embedding=? WHERE id=?", (np.asarray(v, dtype=np.float32).tobytes(), r["id"]))
    conn.commit()


def _vec(blob) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def rescore(conn, embedder, now: datetime | None = None, only_new: bool = True) -> dict:
    now = now or datetime.now(timezone.utc)
    _ensure_embeddings(conn, embedder)
    ups, downs = _vote_counts(conn)
    gated = ups + downs >= MIN_VOTES and min(ups, downs) >= MIN_PER_CLASS

    model = None
    if gated:
        ids, y, w = training_set(conn, now)
        emb = {r["id"]: _vec(r["embedding"]) for r in conn.execute("SELECT id, embedding FROM articles")}
        model = LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000)
        model.fit(np.stack([emb[i] for i in ids]), y, sample_weight=w)

    q = "SELECT id, embedding, sponsored FROM articles"
    if only_new:
        q += " WHERE id NOT IN (SELECT article_id FROM scores)"
    targets = conn.execute(q).fetchall()
    scored_at = now.isoformat()
    counts = {"feed": 0, "filtered": 0}
    for r in targets:
        if r["sponsored"]:  # a fixed rule, not learned: sponsors always go to Filtered out
            p, bucket, reason = None, "filtered", "sponsored"
        elif model is None:
            p, bucket, reason = None, "feed", "cold-start"
        else:
            p = float(model.predict_proba(_vec(r["embedding"]).reshape(1, -1))[0, 1])
            if p >= FILTER_BELOW:
                bucket, reason = "feed", "ok"
            elif zlib.crc32(str(r["id"]).encode()) % EXPLORE_EVERY == 0:
                bucket, reason = "feed", "explore"
            else:
                bucket, reason = "filtered", "low-score"
        conn.execute(
            "INSERT INTO scores(article_id,p,bucket,reason,n_votes,scored_at) VALUES(?,?,?,?,?,?)",
            (r["id"], p, bucket, reason, ups + downs, scored_at),
        )
        counts[bucket] += 1
    conn.commit()
    return {"gated": gated, "n_votes": ups + downs, **counts}
