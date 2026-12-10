from pathlib import Path

from tldr.parse import parse_email, smart_case

FIXTURE = Path(__file__).parent / "fixtures" / "tldr_reference_2026-12-10.txt"


def items():
    return parse_email(FIXTURE.read_text())


def test_finds_all_items_and_flags_sponsors():
    parsed = items()
    assert len(parsed) == 6
    assert {i.title for i in parsed if i.sponsored} == {
        "Acme Makes Widgets Faster Than Ever Before",
        "Reward Hacking Explained",
    }


def test_titles_get_readable_casing_using_the_summaries():
    titles = [i.title for i in items() if not i.sponsored]
    assert "Nvidia Cuts Its CEO's Pay to $1 and Discloses New Legal Challenges" in titles
    assert "OpenAI Ships an Update to Its Agent SDK" in titles


def test_sections_edition_minutes_and_urls():
    by = {i.title: i for i in items()}
    nv = by["Nvidia Cuts Its CEO's Pay to $1 and Discloses New Legal Challenges"]
    assert nv.section == "Big Tech & Startups"
    assert nv.edition == "2026-12-10"
    assert nv.read_minutes == 8  # "(8\nMINUTE READ)" wraps across lines
    assert nv.url == "https://www.wsj.com/tech/nvidia-pay?utm_source=tldrnewsletter"
    assert by["A New Model of the Brain"].section == "Science & Futuristic Technology"
    assert by["Why Rust Is Eating the World"].read_minutes is None


def test_summaries_drop_link_markers_and_footer():
    by = {i.title: i for i in items()}
    brain = by["A New Model of the Brain"].summary
    assert brain == "Researchers trained a model on 113,000 hours of recordings. See the demo."
    last = by["Why Rust Is Eating the World"].summary
    assert last == "A repository about Rust."


def test_smart_case_basics():
    assert smart_case("NVIDIA CUTS ITS CEO'S PAY", {"nvidia": "Nvidia"}) == "Nvidia Cuts Its CEO's Pay"
    assert smart_case("THE END OF THE ROAD", {}) == "The End of the Road"
    assert smart_case("PROGRAMMING, DESIGN & DATA SCIENCE", {}) == "Programming, Design & Data Science"


def test_smart_case_handles_plural_acronyms():
    assert smart_case("LLMS AND OPERATOR SKILL", {}) == "LLMs and Operator Skill"


def test_shouted_header_lines_do_not_leak_into_the_casing_vocabulary():
    from tldr.parse import _vocab
    vocab = _vocab(["TOGETHER WITH [Acme] [4]", "OpenAI ships a GPU option"])
    assert "with" not in vocab and vocab["openai"] == "OpenAI" and vocab["gpu"] == "GPU"
