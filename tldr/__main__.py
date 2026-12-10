"""CLI: python -m tldr {ingest [dir] | rescore | serve}"""

import argparse
import shutil
from pathlib import Path

from . import db, ingest, ranker

ROOT = Path(__file__).resolve().parent.parent


def cmd_ingest(args) -> None:
    inbox = Path(args.dir)
    done = inbox / "done"
    conn = db.connect()
    files = sorted(inbox.glob("*.txt"))
    for f in files:
        stats = ingest.ingest_text(conn, f.stem, f.read_text())
        print(f"{f.name}: {stats}")
        if not stats["parsed"]:
            print(f"WARNING: {f.name} yielded 0 articles (new email layout?); left in {inbox} to retry")
            continue
        done.mkdir(exist_ok=True)
        shutil.move(str(f), done / f.name)
    if files:
        print("scoring:", ranker.rescore(conn, ranker.FastEmbedder()))
    else:
        print("no new emails")


def cmd_rescore(args) -> None:
    print(ranker.rescore(db.connect(), ranker.FastEmbedder(), only_new=False))


def cmd_serve(args) -> None:
    import uvicorn
    from .app import create_app
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port)


def main() -> None:
    p = argparse.ArgumentParser(prog="tldr")
    sub = p.add_subparsers(required=True)
    i = sub.add_parser("ingest", help="parse email bodies (<message-id>.txt) in a directory")
    i.add_argument("dir", nargs="?", default=str(ROOT / "inbox"))
    i.set_defaults(fn=cmd_ingest)
    sub.add_parser("rescore", help="re-score every article with the current model").set_defaults(fn=cmd_rescore)
    s = sub.add_parser("serve", help="run the web app on 127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(fn=cmd_serve)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
