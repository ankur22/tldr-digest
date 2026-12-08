from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from . import db

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


class Vote(BaseModel):
    article_id: int
    vote: Literal["up", "down", "clear"]


def create_app(conn=None) -> FastAPI:
    conn = conn or db.connect()
    app = FastAPI()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Defends against DNS-rebinding: only answer requests addressed to loopback names.
        if request.headers.get("host", "").rsplit(":", 1)[0] not in ALLOWED_HOSTS:
            return JSONResponse({"error": "bad host"}, status_code=400)
        return await call_next(request)

    def page(request: Request, bucket: str):
        counts = {b: len(db.list_articles(conn, b)) for b in ("feed", "filtered")}
        groups: dict[tuple, list] = {}  # (edition, section) in email order, newest edition first
        for a in db.list_articles(conn, bucket):
            groups.setdefault((a["edition"], a["section"]), []).append(a)
        return templates.TemplateResponse(
            request, "index.html",
            {"bucket": bucket, "groups": [(e, s, arts) for (e, s), arts in groups.items()], "counts": counts},
        )

    @app.get("/")
    def feed(request: Request):
        return page(request, "feed")

    @app.get("/filtered")
    def filtered(request: Request):
        return page(request, "filtered")

    @app.post("/api/vote")
    def vote(v: Vote):
        art = db.get_article(conn, v.article_id)
        if not art:
            raise HTTPException(404, "no such article")
        db.record_event(conn, v.article_id, v.vote)
        return {"bucket": db.get_article(conn, v.article_id)["bucket"]}

    @app.get("/go/{article_id}")
    def go(article_id: int):
        art = db.get_article(conn, article_id)
        if not art:
            raise HTTPException(404, "no such article")
        db.record_event(conn, article_id, "click")
        return RedirectResponse(art["url"])

    return app
