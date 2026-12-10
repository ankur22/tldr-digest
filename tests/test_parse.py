from pathlib import Path

from tldr.parse import parse_email, unwrap_tracking_url

FIXTURE = Path(__file__).parent / "fixtures" / "tldr_2026-12-08.txt"


def items():
    return parse_email(FIXTURE.read_text())


def test_flags_sponsors_and_extracts_all_items():
    parsed = items()
    assert len(parsed) == 8
    sponsored = {i.title for i in parsed if i.sponsored}
    assert sponsored == {
        "AI models can't explain themselves. Neither can logs.",
        "Granola Voice Typing, now on Android",
    }
    assert "Tesla, SpaceX Call Off Merger Talks" in [i.title for i in parsed if not i.sponsored]


def test_wrapped_titles_are_joined():
    titles = [i.title for i in items()]
    assert (
        "Inside Nvidia's \"secret agreement\" with Beijing, hidden from the US until last week"
        in titles
    )
    assert (
        "Alphabet's Wing Drone-Delivery Service Expands Partnership With DoorDash"
        in titles
    )


def test_minutes_section_and_edition():
    by = {i.title: i for i in items()}
    tesla = by["Tesla, SpaceX Call Off Merger Talks"]
    assert tesla.read_minutes == 1
    assert tesla.section == "Big Tech & Startups"
    assert tesla.edition == "2026-12-08"
    assert by["The State of Agentic Engineering"].section == "Programming, Design & Data Science"


def test_summary_stops_at_next_item_and_section_markers():
    by = {i.title: i for i in items()}
    s = by["Tesla, SpaceX Call Off Merger Talks"].summary
    assert s.startswith("Tesla and SpaceX were unable")
    assert s.endswith("ended discussions.")
    last = by["Local AI Is Going to Be the Daily Driver"].summary
    assert last == "Your daily driver doesn't need to be a frontier model."


def test_unwraps_tracking_url_to_target():
    by = {i.title: i for i in items()}
    assert by["What if your SVG could take arguments?"].url == (
        "https://patrickbrosset.com/articles/2026-12-07-what-if-your-svg-could-take-arguments/"
        "?utm_source=tldrnewsletter"
    )
    wing = by["Alphabet's Wing Drone-Delivery Service Expands Partnership With DoorDash"]
    assert "reflink=desktopwebshare_permalink" in wing.url and "&utm_source" in wing.url


def test_unwrap_leaves_non_tracking_urls_alone():
    assert unwrap_tracking_url("https://example.com/a") == "https://example.com/a"


WRAPPED = """*TLDR 2026-12-08*
*Some long editorial title that wraps (9 minute
read)*
<https://tracking.tldrnewsletter.com/CL0/https:%2F%2Fa.example.com%2Fx/1/0100000000000000-00000000-0000-0000-0000-000000000000-000000/AAAA=452>

Body one.
*A long sponsored title that wraps onto a second line
(Sponsor)*
<https://tracking.tldrnewsletter.com/CL0/https:%2F%2Fads.example.com%2Fy/1/0100000000000000-00000000-0000-0000-0000-000000000000-000000/BBBB=452>

Buy things.
"""


def test_read_time_wrapped_across_lines_is_parsed():
    item = parse_email(WRAPPED)[0]
    assert item.title == "Some long editorial title that wraps"
    assert item.read_minutes == 9 and not item.sponsored


def test_sponsor_tag_wrapped_across_lines_is_flagged():
    assert [(i.title, i.sponsored) for i in parse_email(WRAPPED)][1] == (
        "A long sponsored title that wraps onto a second line", True)


AI_EMAIL = """*TLDR AI 2026-12-10*
*Headlines & Launches*
*Some model launch (3 minute read)*
<https://tracking.tldrnewsletter.com/CL0/https:%2F%2Fa.example.com%2Fx/1/0100000000000000-00000000-0000-0000-0000-000000000000-000000/AAAA=452>

Summary here.
"""


def test_ai_edition_line_is_parsed_and_not_mistaken_for_a_section():
    (item,) = parse_email(AI_EMAIL)
    assert item.edition == "2026-12-10"
    assert item.section == "Headlines & Launches"
