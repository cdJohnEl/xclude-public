"""The "wait before you loosen" rules, planned pauses and wrong-close passes.

Everything here is plain Python (no Windows, no UI) so it can be tested anywhere.

* Pausing, quitting, removing Xclude and loosening a setting are *requests*: they
  become available after the user's wait (2, 8 or 24 hours) and then stay available
  for READY_WINDOW_SEC. Unused, they lapse. Tightening anything is instant.
* Planned pauses (``schedules``) are weekly or one-off time windows. Adding one is a
  loosening change, so it waits too; removing one is instant.
* A wrong-close pass lets one non-browser program run unscanned for 30 minutes,
  at most twice a day.
"""
import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

READY_WINDOW_SEC = 60 * 60          # a finished wait stays usable for 1 hour
PAUSE_CHOICES_MIN = (30, 60, 180)   # what a pause request can ask for
WRONG_CLOSE_MIN = 30
WRONG_CLOSE_PER_DAY = 2
WRONG_CLOSE_OFFER_SEC = 10 * 60     # the "closed by mistake?" offer lasts 10 minutes
MAX_SCHEDULE_HOURS = 12

KINDS = ("pause", "quit", "settings", "uninstall")

# Settings whose change in this direction makes Xclude *stricter* (applied at once).
# value: "lower" = a smaller number is stricter, "higher" = bigger is stricter,
#        True/False = changing to this value is stricter.
_STRICTER = {
    "visual_threshold": "lower",
    "instant_threshold": "lower",
    "required_strikes": "lower",
    "scan_interval_sec": "lower",
    "ocr_every_n_ticks": "lower",
    "unlock_wait_hours": "higher",
    "allow_force_kill": True,
    "all_monitors": True,
    "smart_browser_tabs": False,   # closing the whole browser window is stricter
    "skip_youtube": False,         # scanning YouTube again is stricter
}
# Lists where removing items is stricter and adding is looser.
_LIST_FIELDS = ("extra_protected_exes", "schedules")
# Changes that don't affect protection: always instant.
NEUTRAL_FIELDS = ("show_toasts", "save_evidence", "note_to_self", "next_steps",
                  "show_after_close", "first_run_done")

FIELD_LABELS = {
    "visual_threshold": "image score to block",
    "instant_threshold": "image score to block at once",
    "required_strikes": "scans in a row",
    "scan_interval_sec": "time between scans",
    "ocr_every_n_ticks": "how often text is checked",
    "unlock_wait_hours": "the wait",
    "allow_force_kill": "force-closing",
    "all_monitors": "watching every monitor",
    "smart_browser_tabs": "closing just the tab",
    "skip_youtube": "skipping YouTube",
    "extra_protected_exes": "programs never scanned",
    "schedules": "planned pauses",
    "start_with_windows": "starting with Windows",
}


# ------------------------------- settings changes -------------------------------

def _is_stricter_or_same(key, old, new) -> bool:
    if old == new:
        return True
    rule = _STRICTER.get(key)
    if rule == "lower":
        return new < old
    if rule == "higher":
        return new > old
    if isinstance(rule, bool):
        return new == rule
    return False


def _list_key(item):
    return json.dumps(item, sort_keys=True) if isinstance(item, dict) else item


def split_changes(old: dict, new: dict) -> Tuple[dict, dict]:
    """Splits a settings change into (apply_now, needs_wait).

    Both are {field: new value}. Fields that didn't change are left out.
    For list fields, removals are applied now and additions wait: apply_now holds
    the old list minus removed items, needs_wait holds the full new list.
    """
    now, wait = {}, {}
    for key, new_val in new.items():
        old_val = old.get(key)
        if old_val == new_val:
            continue
        if key in NEUTRAL_FIELDS:
            now[key] = new_val
        elif key in _LIST_FIELDS:
            new_keys = {_list_key(x) for x in new_val}
            old_keys = {_list_key(x) for x in old_val}
            kept = [x for x in old_val if _list_key(x) in new_keys]
            if len(kept) != len(old_val):
                now[key] = kept
            if new_keys - old_keys:
                wait[key] = new_val
        elif key in _STRICTER:
            (now if _is_stricter_or_same(key, old_val, new_val) else wait)[key] = new_val
        else:
            wait[key] = new_val  # unknown: be safe, treat as loosening
    return now, wait


def describe_fields(keys) -> str:
    names = [FIELD_LABELS.get(k, k.replace("_", " ")) for k in keys]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# ------------------------------- planned pauses -------------------------------

def _parse_hhmm(text: str) -> Optional[Tuple[int, int]]:
    try:
        h, m = str(text).strip().split(":")
        h, m = int(h), int(m)
    except (ValueError, AttributeError):
        return None
    if 0 <= h <= 23 and 0 <= m <= 59:
        return h, m
    return None


def clean_schedules(items) -> List[dict]:
    """Keeps valid planned pauses: {"label", "start": "HH:MM", "end": "HH:MM"} plus either
    "days": [0..6] (Monday = 0, weekly) or "date": "YYYY-MM-DD" (once).
    Same-day windows only, at most MAX_SCHEDULE_HOURS long."""
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        start, end = _parse_hhmm(it.get("start")), _parse_hhmm(it.get("end"))
        if not start or not end:
            continue
        minutes = (end[0] * 60 + end[1]) - (start[0] * 60 + start[1])
        if minutes <= 0 or minutes > MAX_SCHEDULE_HOURS * 60:
            continue
        clean = {"label": str(it.get("label") or "Planned pause").strip()[:40],
                 "start": "%02d:%02d" % start, "end": "%02d:%02d" % end}
        if it.get("date"):
            try:
                clean["date"] = date.fromisoformat(str(it["date"])).isoformat()
            except ValueError:
                continue
        else:
            days = sorted({int(d) for d in it.get("days") or [] if str(d).isdigit() and 0 <= int(d) <= 6})
            if not days:
                continue
            clean["days"] = days
        out.append(clean)
    return out


def active_schedule(schedules: List[dict], now: datetime) -> Optional[Tuple[dict, datetime]]:
    """The planned pause running at `now` (local time), with its end time, or None."""
    for it in clean_schedules(schedules):
        if "date" in it and it["date"] != now.date().isoformat():
            continue
        if "days" in it and now.weekday() not in it["days"]:
            continue
        sh, sm = _parse_hhmm(it["start"])
        eh, em = _parse_hhmm(it["end"])
        start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
        end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
        if start <= now < end:
            return it, end
    return None


def describe_schedule(it: dict) -> str:
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    if "date" in it:
        when = it["date"]
    elif it.get("days") == [0, 1, 2, 3, 4]:
        when = "Weekdays"
    elif it.get("days") == list(range(7)):
        when = "Every day"
    else:
        when = ", ".join(names[d] for d in it.get("days", []))
    return f"{it.get('label', 'Planned pause')}: {when}, {it['start']} to {it['end']}"


# ------------------------------- state -------------------------------

@dataclass
class Request:
    kind: str
    created: float
    ready_at: float
    payload: dict = field(default_factory=dict)

    def status(self, now: float) -> str:
        if now < self.ready_at:
            return "waiting"
        if now < self.ready_at + READY_WINDOW_SEC:
            return "ready"
        return "expired"


@dataclass
class State:
    requests: Dict[str, Request] = field(default_factory=dict)
    pause_until: float = 0.0           # a pause the user confirmed
    skip_schedule_until: float = 0.0   # "resume now" during a planned pause
    exemptions: Dict[str, float] = field(default_factory=dict)   # exe -> until
    wrong_close_used: List[float] = field(default_factory=list)  # times passes were used
    notified_ready: List[str] = field(default_factory=list)      # kinds already announced

    # ---- requests ----

    def request(self, kind: str, wait_hours: int, payload: Optional[dict] = None,
                now: Optional[float] = None) -> Request:
        assert kind in KINDS
        now = time.time() if now is None else now
        req = Request(kind, now, now + wait_hours * 3600, dict(payload or {}))
        self.requests[kind] = req
        if kind in self.notified_ready:
            self.notified_ready.remove(kind)
        return req

    def status(self, kind: str, now: Optional[float] = None) -> str:
        """none, waiting or ready (an expired request is dropped)."""
        now = time.time() if now is None else now
        req = self.requests.get(kind)
        if not req:
            return "none"
        st = req.status(now)
        if st == "expired":
            self.cancel(kind)
            return "none"
        return st

    def take(self, kind: str, now: Optional[float] = None) -> Optional[dict]:
        """Uses a ready request: returns its payload and removes it. None if not ready."""
        if self.status(kind, now) != "ready":
            return None
        return self.requests.pop(kind).payload

    def cancel(self, kind: str) -> None:
        self.requests.pop(kind, None)
        if kind in self.notified_ready:
            self.notified_ready.remove(kind)

    def newly_ready(self, now: Optional[float] = None) -> List[str]:
        """Kinds that became ready since the last call (for a one-time notification)."""
        out = []
        for kind in list(self.requests):
            if self.status(kind, now) == "ready" and kind not in self.notified_ready:
                self.notified_ready.append(kind)
                out.append(kind)
        return out

    # ---- pausing ----

    def paused_reason(self, schedules: List[dict], now: Optional[float] = None) -> Optional[Tuple[str, float]]:
        """(label, until) if Xclude should be paused right now, else None."""
        now = time.time() if now is None else now
        if self.pause_until > now:
            return "Paused", self.pause_until
        found = active_schedule(schedules, datetime.fromtimestamp(now))
        if found:
            item, end = found
            end_ts = end.timestamp()
            if self.skip_schedule_until < end_ts:
                return item["label"], end_ts
        return None

    def resume_now(self, schedules: List[dict], now: Optional[float] = None) -> None:
        """Resuming is stricter, so it is always instant."""
        now = time.time() if now is None else now
        self.pause_until = 0.0
        found = active_schedule(schedules, datetime.fromtimestamp(now))
        if found:
            self.skip_schedule_until = found[1].timestamp()

    # ---- wrong-close passes ----

    def _used_today(self, now: float) -> List[float]:
        today = datetime.fromtimestamp(now).date()
        return [t for t in self.wrong_close_used if datetime.fromtimestamp(t).date() == today]

    def wrong_close_left(self, now: Optional[float] = None) -> int:
        now = time.time() if now is None else now
        return max(0, WRONG_CLOSE_PER_DAY - len(self._used_today(now)))

    def grant_wrong_close(self, exe: str, browsers, now: Optional[float] = None) -> Tuple[bool, str]:
        now = time.time() if now is None else now
        exe = (exe or "").lower()
        if not exe:
            return False, "Xclude couldn't tell which program it closed."
        if exe in browsers:
            return False, "Browsers can't be let through, because one tab can show anything."
        if self.wrong_close_left(now) <= 0:
            return False, f"You've used both passes for today. They come back at midnight."
        self.wrong_close_used = self._used_today(now) + [now]
        self.exemptions[exe] = now + WRONG_CLOSE_MIN * 60
        return True, f"{exe} won't be scanned for {WRONG_CLOSE_MIN} minutes."

    def active_exemptions(self, now: Optional[float] = None) -> Dict[str, float]:
        now = time.time() if now is None else now
        self.exemptions = {e: t for e, t in self.exemptions.items() if t > now}
        return dict(self.exemptions)


def state_to_json(state: State) -> dict:
    d = asdict(state)
    d["requests"] = {k: asdict(v) for k, v in state.requests.items()}
    return d


def state_from_json(raw: dict) -> State:
    st = State()
    try:
        for k, v in (raw.get("requests") or {}).items():
            if k in KINDS:
                st.requests[k] = Request(**v)
        st.pause_until = float(raw.get("pause_until") or 0)
        st.skip_schedule_until = float(raw.get("skip_schedule_until") or 0)
        st.exemptions = {str(k): float(v) for k, v in (raw.get("exemptions") or {}).items()}
        st.wrong_close_used = [float(t) for t in raw.get("wrong_close_used") or []]
        st.notified_ready = [str(k) for k in raw.get("notified_ready") or []]
    except (TypeError, ValueError, AttributeError):
        return State()
    return st


def load_state(path: str) -> State:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return state_from_json(json.load(f))
    except (OSError, ValueError):
        return State()


def save_state(state: State, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state_to_json(state), f, indent=1)
    os.replace(tmp, path)


def fmt_time(ts: float) -> str:
    """'14:05', or 'Tue 14:05' when it isn't today."""
    dt = datetime.fromtimestamp(ts)
    if dt.date() == datetime.now().date():
        return dt.strftime("%H:%M")
    if dt.date() == (datetime.now() + timedelta(days=1)).date():
        return "tomorrow " + dt.strftime("%H:%M")
    return dt.strftime("%a %H:%M")
