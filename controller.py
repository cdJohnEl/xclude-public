"""What the tray menu and windows ask for, without any UI, so it can be tested.

Holds the settings and the commitment state (commitment.py) and applies the rules:
tightening is instant, loosening / pausing / quitting / removing wait.
"""
import time
from dataclasses import asdict
from typing import Callable, Dict, Optional

from app_settings import Settings
from commitment import KINDS, State, split_changes


class Controller:
    def __init__(self, settings: Settings, state: State,
                 save_settings: Callable[[Settings], None],
                 save_state: Callable[[State], None],
                 startup_get: Callable[[], bool] = lambda: False,
                 startup_set: Callable[[bool], None] = lambda on: None,
                 clock: Callable[[], float] = time.time):
        self.settings = settings
        self.state = state
        self._save_settings = save_settings
        self._save_state = save_state
        self.startup_get = startup_get
        self.startup_set = startup_set
        self.clock = clock

    @property
    def wait_hours(self) -> int:
        return self.settings.unlock_wait_hours

    def _persist(self, settings=False):
        if settings:
            self._save_settings(self.settings)
        self._save_state(self.state)

    # ---- settings ----

    def change_settings(self, new: Settings, start_with_windows: Optional[bool] = None) -> Dict:
        """Applies the stricter / neutral part now and queues the looser part.
        Returns {"applied": [fields], "waiting": [fields], "ready_at": time or None}."""
        old = asdict(self.settings)
        now_part, wait_part = split_changes(old, asdict(new.clamp()))
        if start_with_windows is not None and start_with_windows != self.startup_get():
            if start_with_windows:
                self.startup_set(True)
                now_part["start_with_windows"] = True
            else:
                wait_part["start_with_windows"] = False
        for k, v in now_part.items():
            if k != "start_with_windows":
                setattr(self.settings, k, v)
        self.settings.clamp()
        ready_at = None
        if wait_part:
            # Keeps looser changes already waiting; the wait starts again for the combined set.
            # (Uses the wait now in force: a longer wait chosen just now applies already.)
            merged = self.payload("settings")
            merged.update(wait_part)
            ready_at = self.state.request("settings", self.wait_hours, merged, now=self.clock()).ready_at
            wait_part = merged
        self._persist(settings=True)
        return {"applied": sorted(now_part), "waiting": sorted(wait_part), "ready_at": ready_at}

    def apply_waiting_settings(self) -> bool:
        payload = self.state.take("settings", now=self.clock())
        if payload is None:
            return False
        for k, v in payload.items():
            if k == "start_with_windows":
                self.startup_set(bool(v))
            elif hasattr(self.settings, k):
                setattr(self.settings, k, v)
        self.settings.clamp()
        self._persist(settings=True)
        return True

    def set_startup(self, on: bool) -> str:
        """'on', 'off' (instant, only when already off) or 'waiting'."""
        if on:
            self.startup_set(True)
            return "on"
        if not self.startup_get():
            return "off"
        cur = self.state.requests.get("settings")
        payload = dict(cur.payload) if cur else {}
        payload["start_with_windows"] = False
        self.state.request("settings", self.wait_hours, payload, now=self.clock())
        self._persist()
        return "waiting"

    # ---- requests ----

    def request(self, kind: str, payload: Optional[dict] = None) -> float:
        assert kind in KINDS
        req = self.state.request(kind, self.wait_hours, payload, now=self.clock())
        self._persist()
        return req.ready_at

    def status(self, kind: str) -> str:
        return self.state.status(kind, now=self.clock())

    def ready_at(self, kind: str) -> Optional[float]:
        req = self.state.requests.get(kind)
        return req.ready_at if req else None

    def payload(self, kind: str) -> dict:
        req = self.state.requests.get(kind)
        return dict(req.payload) if req else {}

    def cancel(self, kind: str) -> None:
        self.state.cancel(kind)
        self._persist()

    def take(self, kind: str) -> bool:
        """Uses a ready quit / uninstall request."""
        ok = self.state.take(kind, now=self.clock()) is not None
        self._persist()
        return ok

    # ---- pausing ----

    def pause_now(self) -> Optional[float]:
        payload = self.state.take("pause", now=self.clock())
        if payload is None:
            return None
        self.state.pause_until = self.clock() + int(payload.get("minutes", 60)) * 60
        self._persist()
        return self.state.pause_until

    def resume_now(self) -> None:
        self.state.resume_now(self.settings.schedules, now=self.clock())
        self._persist()

    def paused_reason(self):
        return self.state.paused_reason(self.settings.schedules, now=self.clock())

    # ---- wrong-close passes ----

    def wrong_close(self, exe: str, browsers) -> tuple:
        result = self.state.grant_wrong_close(exe, browsers, now=self.clock())
        self._persist()
        return result

    def wrong_close_left(self) -> int:
        return self.state.wrong_close_left(now=self.clock())

    # ---- regular check ----

    def tick(self) -> Dict:
        now = self.clock()
        newly = self.state.newly_ready(now=now)
        expired_before = set(self.state.requests)
        for kind in list(self.state.requests):
            self.state.status(kind, now=now)  # drops lapsed requests
        changed = bool(newly) or set(self.state.requests) != expired_before
        if self.state.pause_until and self.state.pause_until <= now:
            self.state.pause_until = 0.0
            changed = True
        before = dict(self.state.exemptions)
        exemptions = self.state.active_exemptions(now=now)
        if changed or before != exemptions:
            self._persist()
        return {"newly_ready": newly, "paused": self.paused_reason(), "exemptions": exemptions}
