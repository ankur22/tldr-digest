"""Parse the plain-text body of a TLDR newsletter email (as returned by the Gmail connector).

Two layouts exist: the inline layout (``*Title (N minute read)*`` followed by ``<url>``, seen in
manual forwards) and the reference layout (uppercase ``TITLE (N MINUTE READ) [n]`` with the URLs in a
``Links:`` list at the end, seen in the original emails).
"""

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

LINKS_RE = re.compile(r"^Links:\s*\n-+\s*$", re.M)
LINK_ITEM_RE = re.compile(r"^\[(\d+)\]\s+(\S+)", re.M)
REF_ITEM_RE = re.compile(r"^(?P<title>.+?)\s*\((?P<tag>[^()]*)\)\s*\[(?P<n>\d+)\]$")
REF_EDITION_RE = re.compile(r"^TLDR(?: [A-Za-z]+)* (\d{4}-\d{2}-\d{2})$")
MARKER_RE = re.compile(r"\s*\[\d+\]")
SMALL_WORDS = {"a", "an", "the", "and", "or", "but", "nor", "of", "in", "on", "at", "to", "for", "by",
               "vs", "via", "with", "from", "as", "into", "per"}
ACRONYMS = {"ai", "us", "uk", "eu", "ceo", "cto", "cfo", "gpu", "cpu", "api", "sdk", "llm", "cli", "ipo",
            "gpt", "os", "ui", "ux", "ml", "ar", "vr", "tv", "faq", "css", "html", "sql", "aws", "gcp"}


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


def smart_case(text: str, vocab: dict[str, str]) -> str:
    """Turn an ALL-CAPS title into readable title case, reusing casing seen in the email body."""
    first = [True]

    def fix(m: re.Match) -> str:
        word, suffix = m.group(1), m.group(2) or ""
        low = word.lower()
        if any(c.isdigit() for c in word):
            out = word.upper()
        elif low in vocab:
            out = vocab[low]
        elif low in ACRONYMS:
            out = low.upper()
        elif low.endswith("s") and low[:-1] in ACRONYMS:
            out = low[:-1].upper() + "s"
        elif low in SMALL_WORDS and not first[0]:
            out = low
        else:
            out = low.capitalize()
        first[0] = False
        return out + suffix.lower()

    return re.sub(r"([A-Za-z0-9]+)('[A-Za-z]+)?", fix, text)


def _vocab(paragraphs: list[str]) -> dict[str, str]:
    """Words whose casing is not just 'Capitalised' (OpenAI, GPU, iPhone), taken from body text."""
    vocab: dict[str, str] = {}
    for para in paragraphs:
        if re.sub(r"\[[^\]]*\]", "", para).strip() == re.sub(r"\[[^\]]*\]", "", para).strip().upper():
            continue  # a shouted header line says nothing about real casing
        for w in re.findall(r"[A-Za-z][A-Za-z0-9]+", MARKER_RE.sub("", para)):
            internal_caps = any(c.isupper() for c in w[1:])
            if internal_caps and not (w.isupper() and len(w) > 5):  # skip shouted words, keep GPU/OpenAI
                vocab[w.lower()] = w
    return vocab


def _parse_reference(text: str) -> list[Item]:
    m = LINKS_RE.search(text)
    head, tail = (text[:m.start()], text[m.end():]) if m else (text, "")
    links = {int(n): url for n, url in LINK_ITEM_RE.findall(tail)}
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", head)]
    paras = [p for p in paras if p]

    edition = next((REF_EDITION_RE.match(p).group(1) for p in paras if REF_EDITION_RE.match(p)), None)

    # Classify paragraphs into headers (items), sections and summaries, in order.
    blocks: list[tuple[str, object]] = []
    after_emoji = False
    in_footer = False
    for p in paras:
        if any(p.startswith(mk) for mk in FOOTER_MARKERS):
            in_footer = True
        if in_footer:
            continue
        item_m = REF_ITEM_RE.match(p)
        if item_m and item_m.group("title") == item_m.group("title").upper():
            blocks.append(("item", item_m))
        elif not re.search(r"[A-Za-z0-9]", p):
            after_emoji = True
            blocks.append(("break", None))
            continue
        elif after_emoji and p == p.upper() and "[" not in p:
            blocks.append(("section", p))
        else:
            blocks.append(("text", p))
        after_emoji = False

    vocab = _vocab([str(b) for k, b in blocks if k == "text"])
    items: list[Item] = []
    section: str | None = None
    current: dict | None = None

    def close() -> None:
        nonlocal current
        if current:
            items.append(Item(summary=MARKER_RE.sub("", " ".join(current.pop("summary"))).strip(), **current))
        current = None

    for kind, val in blocks:
        if kind == "section":
            close()
            section = smart_case(str(val), {})
        elif kind == "break":
            close()
        elif kind == "item":
            close()
            m = val
            tag = m.group("tag")
            minutes = MINUTES_RE.search(tag)
            current = {
                "title": smart_case(m.group("title"), vocab),
                "url": unwrap_tracking_url(links.get(int(m.group("n")), "")),
                "summary": [], "read_minutes": int(minutes.group(1)) if minutes else None,
                "section": section, "edition": edition, "sponsored": "sponsor" in tag.lower(),
            }
        elif current is not None:
            current["summary"].append(str(val))
    close()
    return [i for i in items if i.url]


def parse_email(text: str) -> list[Item]:
    if LINKS_RE.search(text):
        return _parse_reference(text)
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
