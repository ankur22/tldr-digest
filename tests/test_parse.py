from pathlib import Path

from tldr.parse import parse_email, unwrap_tracking_url

FIXTURE = Path(__file__).parent / "fixtures" / "tldr_2026-12-08.txt"


def items():
    return parse_email(FIXTURE.read_text())


def test_drops_sponsors_and_extracts_all_real_articles():
    titles = [i.title for i in items()]
    assert len(titles) == 6
    assert not any("Sponsor" in t for t in titles)
    assert "Tesla, SpaceX Call Off Merger Talks" in titles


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
