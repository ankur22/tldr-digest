# TL;DR digest

Daily TL;DR emails → deduplicated articles → local web app with 👍/👎 → a model learns what you like.

**Flow**
1. A Gmail filter on the subscribed mailbox forwards TL;DR to a second mailbox that the Gmail connector can read.
2. A Claude scheduled task (prompt template in `scheduled/daily-ingest.md`; fill in the placeholders) reads them via the Gmail connector, saves each body to `inbox/<id>.txt`, and runs `uv run python -m tldr ingest`.
3. `ingest` parses articles, unwraps tracking links, dedupes (canonical URL, then title similarity within 7 days), embeds them locally and scores them.
4. `uv run python -m tldr serve` → http://127.0.0.1:8765 (loopback only; other Host headers are rejected).

**Learning**
- 👍/👎 weight 1.0 (latest wins), a link click is a weak positive (0.2, once per article), no click is never a negative. Weights decay with a 180-day half-life.
- No filtering until 50 votes with ≥15 of each sign. After that only p(interested) < 0.15 goes to *Filtered out*, and ~1 in 10 of those still appears in the Feed ("explore").
- 👍 in Filtered out / 👎 in Feed moves the article immediately.
- Every vote, click and score (`events`, `scores` tables) is kept so models can be compared offline later.

**Dev:** `uv run pytest`. First `ingest`/`rescore` downloads the `BAAI/bge-small-en-v1.5` embedding model (~130 MB) once.
Data lives in `data/tldr.sqlite` (git-ignored, like `inbox/`).

**Start at login (macOS):** `scripts/install-launchd.sh` installs a LaunchAgent that serves the app on 127.0.0.1:8765 and restarts it if it exits; `--uninstall` removes it. Logs go to `data/server.log`.
