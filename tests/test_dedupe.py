from tldr.dedupe import canonical_url, is_same_title


def test_strips_tracking_params_fragment_and_trailing_slash():
    a = canonical_url("http://www.Example.com/post/?utm_source=tldr&id=3&fbclid=x#top")
    assert a == "https://example.com/post?id=3"


def test_equal_after_canonicalisation():
    assert canonical_url("https://example.com/p?utm_medium=a") == canonical_url(
        "http://www.example.com/p/"
    )


def test_title_similarity_matches_near_duplicates_only():
    assert is_same_title(
        "Nvidia's secret agreement with Beijing", "Nvidia's Secret Agreement With Beijing!"
    )
    assert not is_same_title("Tesla, SpaceX call off merger talks", "Blue Origin hits $140B")
