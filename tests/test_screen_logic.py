"""The guard's decision logic, testable on any OS (the Win32 calls are not)."""
from PIL import Image

from moderator import find_banned_terms
from screen_watcher import build_grid, choose_action, redact


def test_ctrl_w_only_when_browser_is_focused():
    assert choose_action("chrome.exe", True, True) == "ctrl_w"
    assert choose_action("chrome.exe", False, True) == "focus_then_ctrl_w"


def test_non_browser_gets_polite_close():
    assert choose_action("winword.exe", True, True) == "close"
    assert choose_action("chrome.exe", True, False) == "close"


def test_protected_programs_are_never_touched():
    for exe in ["explorer.exe", "applicationframehost.exe", "pythonw.exe", "sihost.exe",
                "searchhost.exe", "code.exe", "windowsterminal.exe", ""]:
        assert choose_action(exe, True, True) == "skip", exe


def test_redacted_text_cannot_retrigger_the_guard():
    terms = ["pornhub", "nudes", "free sex", "onlyfans"]
    toast = "Text " + ", ".join(redact(t) for t in terms)
    assert find_banned_terms(toast) == []


def test_grid_covers_monitor_with_offsets():
    img = Image.new("RGB", (1920, 1080))
    regions = build_grid(img, {"left": -1920, "top": 0}, "Mon2")
    assert len(regions) == 11
    assert regions[0].hit_point is None            # full screen -> focused window
    assert regions[2].hit_point == (-1920 + 320, 180)  # top-left zone centre on a left-hand monitor
    assert all(r.name.startswith("Mon2 ") for r in regions)


def test_regions_carry_their_crop_box_for_quick_rechecks():
    img = Image.new("RGB", (1920, 1080))
    mon = {"left": 0, "top": 0, "width": 1920, "height": 1080}
    regions = build_grid(img, mon)
    assert regions[0].box == (0, 0, 1920, 1080)
    assert regions[2].box == (0, 0, 640, 360)
    assert all(r.monitor is mon for r in regions)
    assert all(img.crop(r.box).size == r.image.size for r in regions)


def test_view_boxes_stay_on_screen():
    from screen_watcher import view_boxes

    big, small = view_boxes((0, 0, 640, 360), 1920, 1080)
    assert big == (0, 0, 800, 450)          # clipped at the top-left corner
    assert small[0] > 0 and small[2] < 640


def test_second_look_rules():
    from screen_watcher import confirm_views

    assert confirm_views(0.90, [0.95, 0.80, 0.91], 0.85)      # real content holds up
    assert not confirm_views(0.90, [0.30, 0.20, 0.88], 0.85)  # only the original crop fires
    assert not confirm_views(0.60, [0.95, 0.95, 0.95], 0.85)  # gone in the fresh capture


def test_youtube_titles():
    from screen_watcher import is_youtube_title

    for t in ["YouTube", "YouTube - Google Chrome", "Lofi beats to study to - YouTube",
              "(3) Cooking with Tolu - YouTube - Microsoft​ Edge", "Some video - YouTube - Brave"]:
        assert is_youtube_title(t), t
    for t in ["How YouTube makes money - Wikipedia - Google Chrome", "youtube-dl - GitHub",
              "Pornhub - Google Chrome", "", "My YouTube channel ideas.docx - Word"]:
        assert not is_youtube_title(t), t


def test_scanning_youtube_again_is_instant_and_skipping_it_waits():
    from dataclasses import asdict

    from app_settings import Settings
    from commitment import split_changes

    on = asdict(Settings(skip_youtube=True))
    assert split_changes(on, dict(on, skip_youtube=False)) == ({"skip_youtube": False}, {})
    off = asdict(Settings(skip_youtube=False))
    assert split_changes(off, dict(off, skip_youtube=True)) == ({}, {"skip_youtube": True})


class _FakeWorker:
    alive = True

    def __init__(self, frames):
        self.frames = list(frames)

    def scan(self, monitors):
        return [self.frames.pop(0)]


def _text_guard():
    from screen_watcher import LocalScreenWatcher

    g = object.__new__(LocalScreenWatcher)   # no models, no Windows
    g.required_strikes = 2
    g.all_monitors = True
    g.responses = []
    g._respond = lambda reason, point, score, from_text, img: g.responses.append((reason, point))

    class Sct:
        monitors = [None, {"left": 100, "top": 0, "width": 1920, "height": 1080}]
    return g, Sct()


def test_text_needs_two_checks_in_a_row():
    g, sct = _text_guard()
    w = _FakeWorker([[("porn", (10, 20))], [], [("porn", (10, 20))], [("porn", (12, 22))]])
    streak = {}
    for _ in range(4):
        streak = g._text_check_once(sct, w, streak)
    assert len(g.responses) == 1                    # only after the 3rd + 4th checks
    reason, point = g.responses[0]
    assert "porn" not in reason and point == (112, 22)
