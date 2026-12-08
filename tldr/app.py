from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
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

    def page(request: Request, bucket: str, edition: str | None = None):
        editions = db.list_editions(conn)
        if edition is None:
            edition = editions[0] if editions else None
        elif edition not in editions:
            raise HTTPException(404, "no such day")
        i = editions.index(edition) if edition else None
        newer = editions[i - 1] if i else None  # i == 0 (latest) or None -> no newer day
        older = editions[i + 1] if i is not None and i + 1 < len(editions) else None
        counts = {b: len(db.list_articles(conn, b, edition)) for b in ("feed", "filtered")}
        groups: dict[tuple, list] = {}  # (edition, section) in email order
        for a in db.list_articles(conn, bucket, edition):
            groups.setdefault((a["edition"], a["section"]), []).append(a)
        day_label = datetime.strptime(edition, "%Y-%m-%d").strftime("%A %-d %B %Y") if edition else "No articles yet"
        return templates.TemplateResponse(
            request, "index.html",
            {"bucket": bucket, "edition": edition, "day_label": day_label, "older": older, "newer": newer,
             "groups": [(e, sec, arts) for (e, sec), arts in groups.items()], "counts": counts},
        )

    @app.get("/")
    def feed(request: Request):
        return page(request, "feed")

    @app.get("/filtered")
    def filtered(request: Request):
        return page(request, "filtered")

    @app.get("/day/{edition}")
    def day_feed(request: Request, edition: str):
        return page(request, "feed", edition)

    @app.get("/day/{edition}/filtered")
    def day_filtered(request: Request, edition: str):
        return page(request, "filtered", edition)

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(Path(__file__).parent / "static" / "favicon.svg", media_type="image/svg+xml")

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
