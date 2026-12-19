"""The wait / pause / pass rules (any OS)."""
from dataclasses import asdict
from datetime import datetime

from app_settings import Settings
from commitment import (READY_WINDOW_SEC, State, active_schedule, clean_schedules,
                        load_state, save_state, split_changes)

H = 3600
BROWSERS = {"chrome.exe", "msedge.exe"}


def test_wait_minimum_is_two_hours():
    assert Settings(unlock_wait_hours=0).clamp().unlock_wait_hours == 2
    assert Settings(unlock_wait_hours=5).clamp().unlock_wait_hours == 8
    assert Settings(unlock_wait_hours=99).clamp().unlock_wait_hours == 24


def test_tightening_is_instant_and_loosening_waits():
    old = asdict(Settings())
    new = dict(old, visual_threshold=0.80, required_strikes=3, show_toasts=False,
               unlock_wait_hours=24)
    now, wait = split_changes(old, new)
    assert now == {"visual_threshold": 0.80, "show_toasts": False, "unlock_wait_hours": 24}
    assert wait == {"required_strikes": 3}


def test_shorter_wait_is_loosening():
    old = asdict(Settings(unlock_wait_hours=24))
    now, wait = split_changes(old, dict(old, unlock_wait_hours=2))
    assert now == {} and wait == {"unlock_wait_hours": 2}


def test_list_removals_now_additions_wait():
    old = asdict(Settings(extra_protected_exes=["a.exe", "b.exe"]))
    new = dict(old, extra_protected_exes=["b.exe", "c.exe"])
    now, wait = split_changes(old, new)
    assert now == {"extra_protected_exes": ["b.exe"]}
    assert wait == {"extra_protected_exes": ["b.exe", "c.exe"]}


def test_request_waits_then_is_ready_for_an_hour_then_lapses():
    st = State()
    st.request("pause", 2, {"minutes": 60}, now=0)
    assert st.status("pause", now=H) == "waiting"
    assert st.take("pause", now=H) is None
    assert st.status("pause", now=2 * H) == "ready"
    assert st.newly_ready(now=2 * H) == ["pause"]
    assert st.newly_ready(now=2 * H + 5) == []
    assert st.status("pause", now=2 * H + READY_WINDOW_SEC + 1) == "none"


def test_take_uses_a_ready_request_once():
    st = State()
    st.request("quit", 2, now=0)
    assert st.take("quit", now=2 * H + 1) == {}
    assert st.take("quit", now=2 * H + 2) is None


def test_pause_and_resume_now():
    st = State(pause_until=1000.0)
    assert st.paused_reason([], now=500) == ("Paused", 1000.0)
    st.resume_now([], now=600)
    assert st.paused_reason([], now=601) is None


def test_planned_pause_weekly_and_skip():
    sched = [{"label": "Meeting", "days": [0], "start": "14:00", "end": "15:00"}]
    monday_2_30 = datetime(2026, 12, 21, 14, 30)  # a Monday
    item, end = active_schedule(sched, monday_2_30)
    assert item["label"] == "Meeting" and end.hour == 15
    assert active_schedule(sched, datetime(2026, 12, 22, 14, 30)) is None  # Tuesday
    st = State()
    t = monday_2_30.timestamp()
    assert st.paused_reason(sched, now=t)[0] == "Meeting"
    st.resume_now(sched, now=t)
    assert st.paused_reason(sched, now=t + 60) is None


def test_bad_schedules_are_dropped():
    good = {"label": "x", "date": "2026-12-24", "start": "09:00", "end": "10:30"}
    bad = [{"days": [1], "start": "10:00", "end": "09:00"},       # ends before it starts
           {"days": [1], "start": "00:00", "end": "23:00"},       # longer than 12 h
           {"start": "09:00", "end": "10:00"},                    # no day or date
           {"days": [9], "start": "09:00", "end": "10:00"}]
    assert clean_schedules([good] + bad) == [good]


def test_wrong_close_passes():
    st = State()
    ok, _ = st.grant_wrong_close("chrome.exe", BROWSERS, now=1000)
    assert not ok
    assert st.grant_wrong_close("photoshop.exe", BROWSERS, now=1000)[0]
    assert "photoshop.exe" in st.active_exemptions(now=1000 + 60)
    assert st.active_exemptions(now=1000 + 31 * 60) == {}
    assert st.grant_wrong_close("word.exe", BROWSERS, now=2000)[0]
    assert not st.grant_wrong_close("excel.exe", BROWSERS, now=3000)[0]  # 2 a day


def test_state_round_trip(tmp_path):
    st = State(pause_until=5.0)
    st.request("settings", 8, {"required_strikes": 3}, now=0)
    st.grant_wrong_close("app.exe", BROWSERS, now=10)
    path = str(tmp_path / "state.json")
    save_state(st, path)
    back = load_state(path)
    assert back.requests["settings"].payload == {"required_strikes": 3}
    assert back.pause_until == 5.0 and "app.exe" in back.exemptions
