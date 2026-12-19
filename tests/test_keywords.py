import pytest

from moderator import VERDICT_BLOCK, VERDICT_PASS, VERDICT_REVIEW, classify, find_banned_terms


@pytest.mark.parametrize("text, expected", [
    ("go to PornHub.com", ["pornhub"]),
    ("porno clips", ["porno"]),
    ("send nudes", ["nudes"]),
    ("NSFW warning", ["nsfw"]),
    ("my onlyfans link", ["onlyfans"]),
    ("free sex", ["free sex"]),
    ("sex\nvideo", ["sex video"]),          # OCR line break between the words
    ("Escort service near you", ["escort service"]),
    ("XXXX", ["xxxx"]),
    ("Pornography laws", ["pornography"]),
    ("a pornstar", ["pornstar"]),
])
def test_catches_variants(text, expected):
    assert find_banned_terms(text) == expected


@pytest.mark.parametrize("text", [
    "Sex: Male   Date of birth: 01/02/2000",
    "Sex education class, chapter 4",
    "1998 Ford Escort for sale",
    "Middlesex University",
    "Sussex county",
    "AI 18+ Content Moderation Shield",
    "Content blocked: Closed active browser tab (chrome.exe)",
    "Der Sporn des Hahns",           # whole words only
    "unpornlike",
])
def test_ignores_normal_text(text):
    assert find_banned_terms(text) == []


def test_classify():
    assert classify(0.9, False, 0.75, 0.45) == VERDICT_BLOCK
    assert classify(0.1, True, 0.75, 0.45) == VERDICT_BLOCK
    assert classify(0.5, False, 0.75, 0.45) == VERDICT_REVIEW
    assert classify(0.1, False, 0.75, 0.45) == VERDICT_PASS


@pytest.mark.parametrize("text", [
    "Best #foodporn in Lagos",
    "r/EarthPorn wallpapers",
    "this is pure food porn",
])
def test_ignores_everyday_porn_compounds(text):
    assert find_banned_terms(text) == []


def test_real_porn_words_still_caught_next_to_benign_ones():
    assert find_banned_terms("food porn and pornhub") == ["pornhub"]


def _box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def test_split_phrase_on_one_line_is_joined():
    from moderator import group_text_lines

    lines = group_text_lines([(_box(100, 50, 140, 70), "sex", 0.9),
                              (_box(146, 50, 200, 70), "video", 0.9)])
    assert [t for t, _ in lines] == ["sex video"]


def test_unrelated_boxes_are_not_joined():
    """A YouTube LIVE badge above/beside an unrelated title must not read as 'live sex'."""
    from moderator import group_text_lines

    lines = group_text_lines([(_box(10, 300, 50, 316), "LIVE", 0.95),            # badge on a thumbnail
                              (_box(400, 300, 700, 330), "Sex Education S4", 0.9),  # far away, bigger text
                              (_box(10, 340, 60, 356), "Hot", 0.9),
                              (_box(10, 380, 200, 400), "sex ed explained", 0.9)])  # next line down
    # The old way (all boxes joined into one string) read this screen as "live sex", "hot sex".
    assert find_banned_terms(" ".join(t for t, _ in lines)) == ["hot sex", "live sex"]
    assert len(lines) == 4
    for t, _ in lines:
        assert find_banned_terms(t) == []


def test_low_confidence_reads_are_ignored():
    from moderator import group_text_lines

    assert group_text_lines([(_box(0, 0, 40, 20), "porn", 0.2)]) == []
