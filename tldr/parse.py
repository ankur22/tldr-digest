"""Parse the plain-text body of a TLDR newsletter email (as returned by the Gmail connector)."""

import re
from dataclasses import dataclass
from urllib.parse import unquote

# *Title, possibly wrapped over lines (5 minute read)*\n<https://...>
ITEM_RE = re.compile(r"^\*(?P<title>[^*\n][^*]*?)\((?P<tag>[^()*]*)\)\*\s*\n<(?P<url>https?://[^>\s]+)>", re.M)
SECTION_RE = re.compile(r"^\*([^*\n()]+)\*$", re.M)
EDITION_RE = re.compile(r"^\*TLDR(?: [A-Za-z]+)* (\d{4}-\d{2}-\d{2})\*$", re.M)  # e.g. "TLDR 2026-12-08", "TLDR AI 2026-12-10"
TRACKING_RE = re.compile(r"^https?://tracking\.tldrnewsletter\.com/CL0/(.+?)/\d+/[0-9a-f]+(?:-[0-9a-f]+)+/")
MINUTES_RE = re.compile(r"(\d+)\s*minute\s+read", re.I)
FOOTER_MARKERS = ("Love TLDR?", "Thanks for reading", "Want to advertise")


@dataclass
class Item:
    title: str
    url: str
    summary: str
    read_minutes: int | None
    section: str | None
    edition: str | None
    sponsored: bool = False


def unwrap_tracking_url(url: str) -> str:
    m = TRACKING_RE.match(url)
    return unquote(m.group(1)) if m else url


def _clean_summary(segment: str) -> str:
    cut = len(segment)
    for marker in FOOTER_MARKERS:
        i = segment.find(marker)
        if i != -1:
            cut = min(cut, i)
    lines = [ln.strip() for ln in segment[:cut].splitlines()]
    lines = [ln for ln in lines if not ln.startswith("<http")]
    while lines and (not lines[-1] or not re.search(r"\w", lines[-1]) or SECTION_RE.fullmatch(lines[-1])):
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def parse_email(text: str) -> list[Item]:
    edition_m = EDITION_RE.search(text)
    edition = edition_m.group(1) if edition_m else None
    sections = [(m.start(), m.group(1).strip()) for m in SECTION_RE.finditer(text) if not m.group(1).startswith("TLDR ")]
    matches = list(ITEM_RE.finditer(text))
    items: list[Item] = []
    for i, m in enumerate(matches):
        tag = m.group("tag").strip()
        sponsored = "sponsor" in tag.lower()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        minutes_m = MINUTES_RE.search(tag)
        section = None
        for pos, name in sections:
            if pos < m.start():
                section = name
        items.append(
            Item(
                title=re.sub(r"\s+", " ", m.group("title")).strip(),
                url=unwrap_tracking_url(m.group("url")),
                summary=_clean_summary(text[m.end():end]),
                read_minutes=int(minutes_m.group(1)) if minutes_m else None,
                section=section,
                edition=edition,
                sponsored=sponsored,
            )
        )
    return items
