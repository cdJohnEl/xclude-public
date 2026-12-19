"""Tray actions and their waits (any OS)."""
from dataclasses import replace

from app_settings import Settings
from commitment import READY_WINDOW_SEC, State
from controller import Controller

H = 3600


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def make(settings=None, startup=True):
    clock = Clock()
    box = {"startup": startup}
    c = Controller(settings or Settings(), State(), lambda s: None, lambda s: None,
                   startup_get=lambda: box["startup"],
                   startup_set=lambda on: box.__setitem__("startup", on), clock=clock)
    return c, clock, box


def test_pause_needs_the_wait_then_lasts_its_length():
    c, clock, _ = make()
    c.request("pause", {"minutes": 60})
    assert c.pause_now() is None
    clock.t += 2 * H
    until = c.pause_now()
    assert until == clock.t + 60 * 60
    assert c.paused_reason()[0] == "Paused"
    c.resume_now()                      # resuming is instant
    assert c.paused_reason() is None


def test_quit_request_lapses_if_unused():
    c, clock, _ = make()
    c.request("quit")
    clock.t += 2 * H + READY_WINDOW_SEC + 1
    assert c.take("quit") is False


def test_settings_split_and_apply_after_wait():
    c, clock, box = make()
    new = replace(c.settings, visual_threshold=0.80, required_strikes=4)
    res = c.change_settings(new, start_with_windows=False)
    assert res["applied"] == ["visual_threshold"]
    assert res["waiting"] == ["required_strikes", "start_with_windows"]
    assert c.settings.visual_threshold == 0.80 and c.settings.required_strikes == 2
    assert box["startup"] is True
    clock.t += 2 * H
    assert c.apply_waiting_settings() is True
    assert c.settings.required_strikes == 4 and box["startup"] is False


def test_turning_startup_on_is_instant_and_off_waits():
    c, clock, box = make(startup=False)
    assert c.set_startup(True) == "on" and box["startup"]
    assert c.set_startup(False) == "waiting" and box["startup"]


def test_longer_wait_applies_at_once_to_later_requests():
    c, clock, _ = make()
    c.change_settings(replace(c.settings, unlock_wait_hours=24))
    assert c.request("quit") == clock.t + 24 * H


def test_tick_announces_ready_once():
    c, clock, _ = make()
    c.request("uninstall")
    clock.t += 2 * H
    assert c.tick()["newly_ready"] == ["uninstall"]
    assert c.tick()["newly_ready"] == []


def test_second_looser_change_keeps_the_first():
    c, clock, _ = make()
    c.change_settings(replace(c.settings, required_strikes=4))
    res = c.change_settings(replace(c.settings, scan_interval_sec=1.0))
    assert res["waiting"] == ["required_strikes", "scan_interval_sec"]
    clock.t += 2 * H
    c.apply_waiting_settings()
    assert c.settings.required_strikes == 4 and c.settings.scan_interval_sec == 1.0
