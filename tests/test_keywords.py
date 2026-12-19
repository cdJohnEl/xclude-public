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
])
def test_ignores_normal_text(text):
    assert find_banned_terms(text) == []


def test_classify():
    assert classify(0.9, False, 0.75, 0.45) == VERDICT_BLOCK
    assert classify(0.1, True, 0.75, 0.45) == VERDICT_BLOCK
    assert classify(0.5, False, 0.75, 0.45) == VERDICT_REVIEW
    assert classify(0.1, False, 0.75, 0.45) == VERDICT_PASS
