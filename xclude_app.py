"""Xclude for Windows: the screen guard as a system-tray app.

Tray menu: Pause / Resume, Settings..., Start with Windows, Open log, Quit.
The guard runs in a background thread; the Settings window (tkinter) runs on the
main thread; the tray icon (pystray) runs its own thread.

Run from source:  pythonw xclude_app.py
Packaged:         Xclude.exe  (see windows/BUILD_WINDOWS.md)
"""
import logging
import logging.handlers
import os
import queue
import subprocess
import sys
import threading
import time

APP_TITLE = "Xclude"
MUTEX_NAME = "Xclude.SingleInstance"  # the installer checks this name too (AppMutex)


# ------------------------------- early setup -------------------------------

def _resource_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _use_bundled_models() -> None:
    """The installer ships the model files, so the first start needs no download.
    Must run before moderator / opennsfw2 / easyocr are imported."""
    models = os.path.join(_resource_dir(), "models")
    if os.path.isfile(os.path.join(models, ".opennsfw2", "weights", "open_nsfw_weights.h5")):
        os.environ.setdefault("OPENNSFW2_HOME", models)
    if os.path.isfile(os.path.join(models, "easyocr", "model", "craft_mlt_25k.pth")):
        os.environ.setdefault("EASYOCR_MODULE_PATH", os.path.join(models, "easyocr"))
    os.environ.setdefault("KERAS_BACKEND", "torch")


def _setup_logging() -> logging.Logger:
    from app_settings import data_dir, log_path

    os.makedirs(data_dir(), exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        log_path(), maxBytes=1_000_000, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(message)s",
                                           "%Y-%m-%d %H:%M:%S"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)

    # A windowed exe has no console: sys.stdout / sys.stderr are None, and libraries
    # that print (download progress bars etc.) would crash. Send them to a file.
    if sys.stdout is None or sys.stderr is None:
        stream = open(os.path.join(data_dir(), "console.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    return logging.getLogger("xclude")


def _already_running() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _already_running.handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)  # kept open
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


# --------------------------------- icons ---------------------------------

def make_icon_image(state: str = "on", size: int = 64):
    """The Xclude soft X: amber = watching, dim amber = starting, grey = paused, coral = error."""
    from brand_icons import tray_icon

    return tray_icon(state, size)


# ------------------------------- the app -------------------------------

class TrayApp:
    def __init__(self, background: bool):
        import tkinter as tk

        from app_settings import (is_startup_enabled, load_settings, save_settings,
                                  set_startup_enabled, state_path)
        from commitment import load_state, save_state
        from controller import Controller

        self.log = logging.getLogger("xclude")
        self.background = background
        self.c = Controller(load_settings(), load_state(state_path()), save_settings,
                            lambda st: save_state(st, state_path()),
                            startup_get=is_startup_enabled, startup_set=self._set_startup_safe)
        self._raw_set_startup = set_startup_enabled
        self.guard = "loading"          # loading | on | error  (pausing is worked out on top)
        self.pause_info = None          # (label, until) while paused
        self.watcher = None
        self.calls: "queue.Queue" = queue.Queue()  # work for the tkinter thread
        self.settings_window = None
        self.card = None
        self.last_event = None          # (event, time) of the latest close, for the tray offer
        self._last_icon_key = None
        self._written_wait = None

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_TITLE)

        import pystray

        self.icon = pystray.Icon("xclude", make_icon_image("loading"), APP_TITLE + ": starting...",
                                 menu=self._menu(pystray))

    @property
    def settings(self):
        return self.c.settings

    def _set_startup_safe(self, on: bool):
        try:
            self._raw_set_startup(on)
        except OSError:
            self.log.exception("Could not change the start-with-Windows setting")

    def ui(self, fn, *args):
        """Runs fn on the tkinter thread (tray clicks arrive on pystray's thread)."""
        self.calls.put(lambda: fn(*args))

    # ---------------------------------------------------------------- tray menu

    def _menu(self, pystray):
        from commitment import PAUSE_CHOICES_MIN, WRONG_CLOSE_MIN

        I = pystray.MenuItem
        M = pystray.Menu
        st = self.c.status

        def minutes_text(m):
            return f"{m} minutes" if m < 60 else (f"{m // 60} hour" + ("s" if m >= 120 else ""))

        def ready_at(kind):
            from commitment import fmt_time
            at = self.c.ready_at(kind)
            return fmt_time(at) if at else ""

        def ready_until(kind):
            from commitment import READY_WINDOW_SEC, fmt_time
            at = self.c.ready_at(kind)
            return fmt_time(at + READY_WINDOW_SEC) if at else ""

        def pause_minutes():
            return int(self.c.payload("pause").get("minutes", 60))

        pause_items = [
            I(lambda _, m=m: f"Ask to pause for {minutes_text(m)} (ready in {self.c.wait_hours} h)",
              self._pause_action(m),
              visible=lambda _: st("pause") == "none")
            for m in PAUSE_CHOICES_MIN
        ] + [
            I(lambda _: f"Pause for {minutes_text(pause_minutes())}: ready at {ready_at('pause')}", None,
              enabled=False, visible=lambda _: st("pause") == "waiting"),
            I(lambda _: f"Pause now for {minutes_text(pause_minutes())} (ready until {ready_until('pause')})",
              lambda: self.ui(self._pause_now), visible=lambda _: st("pause") == "ready"),
            I("Cancel the pause request", lambda: self.ui(self._cancel, "pause"),
              visible=lambda _: st("pause") != "none"),
        ]
        quit_items = [
            I(lambda _: f"Ask to quit (ready in {self.c.wait_hours} hours)", lambda: self.ui(self._request, "quit"),
              visible=lambda _: st("quit") == "none"),
            I(lambda _: f"Quit: ready at {ready_at('quit')}", None, enabled=False,
              visible=lambda _: st("quit") == "waiting"),
            I(lambda _: f"Quit now (ready until {ready_until('quit')})", lambda: self.ui(self._quit_now),
              visible=lambda _: st("quit") == "ready"),
            I("Cancel the quit request", lambda: self.ui(self._cancel, "quit"),
              visible=lambda _: st("quit") != "none"),
        ]
        remove_items = [
            I(lambda _: f"Ask to remove Xclude (ready in {self.c.wait_hours} hours)",
              lambda: self.ui(self._request, "uninstall"), visible=lambda _: st("uninstall") == "none"),
            I(lambda _: f"Removal: ready at {ready_at('uninstall')}", None, enabled=False,
              visible=lambda _: st("uninstall") == "waiting"),
            I(lambda _: f"Remove Xclude now (ready until {ready_until('uninstall')})",
              lambda: self.ui(self._uninstall_now), visible=lambda _: st("uninstall") == "ready"),
            I("Cancel the removal request", lambda: self.ui(self._cancel, "uninstall"),
              visible=lambda _: st("uninstall") != "none"),
        ]
        settings_items = [
            I(lambda _: f"Looser settings: ready at {ready_at('settings')}", None, enabled=False,
              visible=lambda _: st("settings") == "waiting"),
            I("Apply looser settings now", lambda: self.ui(self._apply_waiting_settings),
              visible=lambda _: st("settings") == "ready"),
            I("Cancel looser settings", lambda: self.ui(self._cancel, "settings"),
              visible=lambda _: st("settings") != "none"),
        ]

        return M(
            I(lambda _: f"Status: {self._status_text()}", None, enabled=False),
            M.SEPARATOR,
            I("Resume now", lambda: self.ui(self._resume_now), visible=lambda _: self.pause_info is not None),
            I("Pause", M(*pause_items), visible=lambda _: self.pause_info is None and self.guard == "on"),
            I(lambda _: (f"Closed by mistake? Allow {self.last_event[0].get('exe')} for "
                         f"{WRONG_CLOSE_MIN} min ({self.c.wrong_close_left()} left today)")
              if self.last_event else "", lambda: self.ui(self._wrong_close_from_tray),
              visible=lambda _: self._mistake_offer_open()),
            *settings_items,
            I("Settings...", lambda: self.ui(self._open_settings), default=True),
            I("Start with Windows", lambda: self.ui(self._toggle_startup),
              checked=lambda _: self.c.startup_get()),
            I("Open log", self._open_log),
            M.SEPARATOR,
            I("Quit", M(*quit_items)),
            I("Remove Xclude", M(*remove_items), visible=lambda _: getattr(sys, "frozen", False)),
        )

    def _pause_action(self, minutes):
        return lambda: self.ui(self._request_pause, minutes)

    def _status_text(self) -> str:
        from commitment import fmt_time

        if self.guard == "loading":
            return "starting (loading models)"
        if self.guard == "error":
            return "stopped by an error, see log"
        if self.pause_info:
            label, until = self.pause_info
            prefix = "paused" if label == "Paused" else f"{label}, paused"
            return f"{prefix} until {fmt_time(until)}"
        return "watching"

    def _refresh_icon(self, force=False):
        state = self.guard if self.guard != "on" else ("paused" if self.pause_info else "on")
        key = (state, self._status_text())
        if key != self._last_icon_key or force:
            self._last_icon_key = key
            self.icon.icon = make_icon_image(state)
            self.icon.title = f"{APP_TITLE}: {self._status_text()}"
        self.icon.update_menu()

    def notify(self, message: str):
        try:
            self.icon.notify(message, APP_TITLE)
        except Exception:
            pass

    # ---------------------------------------------------------------- actions (tk thread)

    def _request(self, kind, payload=None):
        from commitment import fmt_time

        at = self.c.request(kind, payload)
        what = {"quit": "Quitting", "uninstall": "Removing Xclude", "pause": "Your pause"}[kind]
        self.notify(f"{what} will be ready at {fmt_time(at)}. If the urge passes first, "
                    "you can cancel it from the tray menu.")
        self.log.info("Requested %s, ready at %s", kind, fmt_time(at))
        self._refresh_icon()

    def _request_pause(self, minutes):
        self._request("pause", {"minutes": minutes})

    def _cancel(self, kind):
        self.c.cancel(kind)
        self.log.info("Cancelled the %s request", kind)
        self._refresh_icon()

    def _pause_now(self):
        if self.c.pause_now():
            self.log.info("Paused from the tray")
        self._tick(reschedule=False)

    def _resume_now(self):
        self.c.resume_now()
        self.log.info("Resumed from the tray")
        self._tick(reschedule=False)

    def _quit_now(self):
        if self.c.take("quit"):
            self.quit()

    def _apply_waiting_settings(self):
        if self.c.apply_waiting_settings():
            self._sync_watcher()
            self.notify("Your looser settings are on now.")
        self._refresh_icon()

    def _toggle_startup(self):
        result = self.c.set_startup(not self.c.startup_get())
        if result == "waiting":
            from commitment import fmt_time
            self.notify(f"Turning off start-up waits until {fmt_time(self.c.ready_at('settings'))}, "
                        "like other looser settings.")
        self._refresh_icon()

    def _mistake_offer_open(self) -> bool:
        from commitment import WRONG_CLOSE_OFFER_SEC

        if not self.last_event:
            return False
        ev, t = self.last_event
        return (ev.get("acted") and ev.get("exe") and not ev.get("browser")
                and time.time() - t < WRONG_CLOSE_OFFER_SEC and self.c.wrong_close_left() > 0)

    def _wrong_close(self, exe):
        from screen_watcher import BROWSER_EXES

        ok, msg = self.c.wrong_close(exe, BROWSER_EXES)
        self.log.info("Wrong-close pass for %s: %s", exe, msg)
        if ok:
            self.last_event = None
            self._tick(reschedule=False)
        return ok, msg

    def _wrong_close_from_tray(self):
        if self.last_event:
            ok, msg = self._wrong_close(self.last_event[0].get("exe"))
            self.notify(msg)

    def _uninstall_now(self):
        import glob
        from datetime import datetime, timedelta

        uninstallers = sorted(glob.glob(os.path.join(os.path.dirname(sys.executable), "unins*.exe")))
        if not uninstallers:
            self.notify("Couldn't find Xclude's uninstaller. Use Windows Settings > Apps instead.")
            return
        if not self.c.take("uninstall"):
            return
        # Tells the uninstaller the wait is done (it checks this window, see installer.iss).
        until = (datetime.now() + timedelta(minutes=15)).strftime("%Y%m%d%H%M%S")
        _reg_set("UninstallReadyUntil", until)
        self.log.info("Starting the uninstaller")
        subprocess.Popen([uninstallers[-1]])
        self.quit()  # the uninstaller then sees Xclude closed and goes ahead

    def _wipe_data(self):
        from app_settings import data_dir
        import shutil

        root = logging.getLogger()
        for h in root.handlers:
            if isinstance(h, logging.FileHandler):
                h.acquire()
                try:
                    if h.stream:
                        h.stream.close()
                    base = h.baseFilename
                    for path in [base] + [f"{base}.{i}" for i in range(1, 10)]:
                        if os.path.exists(path):
                            os.remove(path)
                    h.stream = h._open()
                finally:
                    h.release()
        console = os.path.join(data_dir(), "console.log")
        for stream in (sys.stdout, sys.stderr):
            if getattr(stream, "name", "") == console:
                stream.seek(0)
                stream.truncate()
        shutil.rmtree(os.path.join(data_dir(), "flagged_captures"), ignore_errors=True)
        self.notify("The log and saved screenshots are deleted.")

    # ---------------------------------------------------------------- closes

    def _on_alert(self, event):  # guard thread
        self.ui(self._after_close, event)

    def _after_close(self, event):
        self.last_event = (event, time.time())
        self._refresh_icon()
        if not (self.settings.show_after_close and event.get("acted")):
            return
        from dialogs import AfterCloseCard

        if self.card is not None:
            try:
                self.card.window.destroy()
            except Exception:
                pass
        self.card = AfterCloseCard(self.root, self.settings, event, self.c.wrong_close_left(),
                                   on_wrong_close=self._wrong_close, on_close=self._card_closed)

    def _card_closed(self):
        self.card = None

    # ---------------------------------------------------------------- windows

    def _open_settings(self):
        if self.settings_window is not None:
            self.settings_window.window.lift()
            self.settings_window.window.focus_force()
            return
        from settings_window import SettingsWindow

        self.settings_window = SettingsWindow(
            self.root, self.c, on_saved=self._settings_saved, on_close=self._settings_closed,
            wipe_data=self._wipe_data, on_request_action=self._request_action)

    def _request_action(self, kind, action):
        if action == "cancel":
            self._cancel(kind)
        elif kind == "settings":
            self._apply_waiting_settings()
        elif kind == "pause":
            self._pause_now()

    def _settings_closed(self):
        self.settings_window = None

    def _settings_saved(self, result):
        self._sync_watcher()
        self.log.info("Settings saved. Applied now: %s. Waiting: %s", result["applied"], result["waiting"])
        self._tick(reschedule=False)

    def _first_run(self):
        from dialogs import WelcomeWindow

        def done(wait_hours, note, steps):
            s = self.settings
            s.unlock_wait_hours, s.note_to_self, s.next_steps = wait_hours, note, steps
            s.first_run_done = True
            s.clamp()
            self.c._persist(settings=True)
            self.log.info("First-run choices saved (wait %s hours)", s.unlock_wait_hours)

        WelcomeWindow(self.root, self.settings, done)

    def _sync_watcher(self):
        if self.watcher:
            self.watcher.update_settings(**self.settings.watcher_kwargs(),
                                         extra_protected_exes=self.settings.extra_protected_exes)

    # ---------------------------------------------------------------- the guard thread

    def _run_guard(self):
        try:
            from screen_watcher import LocalScreenWatcher

            self.watcher = LocalScreenWatcher(on_alert=self._on_alert, **self.settings.watcher_kwargs())
            self.watcher.update_settings(extra_protected_exes=self.settings.extra_protected_exes)
            if self.pause_info:
                self.watcher.pause()
            # Load the image model now, so "watching" really means watching.
            from PIL import Image
            self.watcher.engine.score_images([Image.new("RGB", (224, 224))])
            self.guard = "on"
            self.ui(self._refresh_icon, True)
            if not self.background:
                self.notify("Xclude is on. Right-click the X in the tray for options.")
            self.watcher.start()
        except Exception as exc:
            self.log.exception("The guard stopped because of an error")
            self.guard = "error"
            self.ui(self._refresh_icon, True)
            self.notify(f"Xclude stopped: {exc}. Open the log from the tray menu.")

    # ---------------------------------------------------------------- once a second

    def _tick(self, reschedule=True):
        try:
            res = self.c.tick()
            self.pause_info = res["paused"]
            if self.watcher:
                if self.pause_info and not self.watcher.paused:
                    self.watcher.pause()
                elif not self.pause_info and self.watcher.paused:
                    self.watcher.resume()
                self.watcher.temp_exempt_exes = res["exemptions"]
            for kind in res["newly_ready"]:
                self.notify(_READY_TEXT[kind])
            self._poll_registry()
            self._refresh_icon()
        except Exception:
            self.log.exception("Regular check failed")
        if reschedule:
            self.root.after(1000, self._tick)

    def _poll_registry(self):
        if self._written_wait != self.settings.unlock_wait_hours:
            _reg_set("WaitHours", int(self.settings.unlock_wait_hours))
            self._written_wait = self.settings.unlock_wait_hours
        # The uninstaller sets this when someone tries to remove Xclude before the wait.
        if _reg_pop("UninstallRequested") and self.c.status("uninstall") == "none":
            self._request("uninstall")

    def _open_log(self, *_):
        from app_settings import data_dir, log_path

        path = log_path() if os.path.exists(log_path()) else data_dir()
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - opens in the default viewer
        else:
            subprocess.Popen(["xdg-open", path])

    # ---------------------------------------------------------------- lifecycle

    def _pump(self):
        while True:
            try:
                fn = self.calls.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                self.log.exception("Tray action failed")
        self.root.after(150, self._pump)

    def quit(self):
        self.log.info("Quit from the tray")
        if self.watcher:
            self.watcher.stop()
        self.icon.stop()
        self.root.quit()

    def run(self):
        self.icon.run_detached()
        self._tick(reschedule=False)
        threading.Thread(target=self._run_guard, name="guard", daemon=True).start()
        self.root.after(150, self._pump)
        self.root.after(1000, self._tick)
        if not self.settings.first_run_done:
            self.root.after(300, self._first_run)
        self.root.mainloop()


_READY_TEXT = {
    "pause": "Your pause is ready. Right-click the X > Pause > Pause now. It stays ready for an hour.",
    "quit": "Quitting is ready. Right-click the X > Quit > Quit now. It stays ready for an hour.",
    "settings": "Your looser settings are ready. Right-click the X > Apply looser settings now.",
    "uninstall": "Removal is ready. Right-click the X > Remove Xclude > Remove Xclude now.",
}

REG_KEY = r"Software\Xclude"


def _reg_set(name, value):
    if sys.platform != "win32":
        return
    import winreg

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
            if isinstance(value, int):
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
            else:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, str(value))
    except OSError:
        logging.getLogger("xclude").exception("Could not write %s", name)


def _reg_pop(name) -> bool:
    """True (and removes the value) if it exists."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
            winreg.QueryValueEx(key, name)
            winreg.DeleteValue(key, name)
            return True
    except OSError:
        return False


def self_test() -> int:
    """`Xclude.exe --self-test`: loads every part and both models, then exits.
    Used by the build workflow to prove the packaged exe works. Result in the log."""
    log = logging.getLogger("xclude")
    os.environ.setdefault("TORCHVISION_WARN_WHEN_EXTENSION_LOADING_FAILS", "1")
    logging.captureWarnings(True)
    try:
        import tkinter  # noqa: F401

        import pystray  # noqa: F401
        from PIL import Image, ImageDraw, ImageFont

        import screen_watcher  # noqa: F401
        from moderator import ContentModerationEngine

        if sys.platform == "win32":
            import mss  # noqa: F401
            import winotify  # noqa: F401

        engine = ContentModerationEngine(ocr_max_width=1920)
        score = engine.analyze_visual_nsfw(Image.new("RGB", (224, 224), (90, 140, 200)))
        batch = engine.score_images([Image.new("RGB", (300, 200), c) for c in ("red", "green", "blue")])
        log.info("SELF-TEST batch scores: %s", [round(x, 3) for x in batch])
        if len(batch) != 3:
            raise RuntimeError("batch scoring returned the wrong number of scores")
        img = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(img).text((20, 60), "free porn videos", fill="black",
                                 font=ImageFont.load_default(size=64))
        hits = engine.locate_banned_text(img)
        log.info("SELF-TEST image score on a plain image: %.3f", score)
        log.info("SELF-TEST text hits: %s", [t for t, _ in hits])
        if score > 0.5:
            raise RuntimeError(f"plain image scored {score:.2f}")
        if not hits:
            raise RuntimeError("OCR did not find the test phrase")
        if sys.platform == "win32":
            _measure_speed(log)
        log.info("SELF-TEST PASSED")
        return 0
    except Exception:
        log.exception("SELF-TEST FAILED")
        return 1


def _measure_speed(log) -> None:
    """Times the image check on this PC, with the text reader busy at the same time
    (the worst case), and logs how long a block takes at the default settings."""
    import statistics
    import time

    from PIL import Image

    from screen_watcher import LocalScreenWatcher, build_grid

    w = LocalScreenWatcher(show_toasts=False)
    busy = threading.Event()

    from ocr_worker import OcrWorker

    worker = OcrWorker(ocr_max_width=w.engine.ocr_max_width)
    with w._mss.MSS() as sct:
        monitors = [m for m, _ in w._monitors(sct)]
    t0 = time.perf_counter()
    worker.scan(monitors)
    log.info("SPEED one text read (background process): %.2f s", time.perf_counter() - t0)

    def keep_ocr_busy():  # the real setup: text reader busy in its low-priority process
        while not busy.is_set():
            worker.scan(monitors)

    with w._mss.MSS() as sct:
        mon = sct.monitors[1]
    log.info("SPEED screen %sx%s, %d CPU threads", mon["width"], mon["height"], os.cpu_count() or 0)
    alone = w.measure_scan_seconds(10)
    t = threading.Thread(target=keep_ocr_busy, daemon=True)
    t.start()
    time.sleep(1.0)
    with_ocr = w.measure_scan_seconds(12)
    busy.set()
    t.join(timeout=60)
    worker.close()

    rechecks = []
    with w._mss.MSS() as sct:
        regions = build_grid(Image.new("RGB", (mon["width"], mon["height"])), mon)
        for _ in range(5):
            t0 = time.perf_counter()
            w._recheck(sct, regions[4])
            rechecks.append(time.perf_counter() - t0)
    log.info("SPEED quick re-check of one region: slowest %.2f s", max(rechecks))

    for name, times in (("image pass alone", alone), ("image pass while text reader runs", with_ocr)):
        log.info("SPEED %s: median %.2f s, slowest %.2f s", name,
                 statistics.median(times), max(times))
    scan = max(max(with_ocr), w.scan_interval_sec)
    # Worst case: the image appears just after a pass started, so one pass is wasted.
    instant = scan + max(with_ocr) + 0.3          # +0.3 s for closing the tab/window
    two_strikes = instant + (w.required_strikes - 1) * (max(rechecks) + 0.05)
    log.info("SPEED worst-case time to close: very sure match %.1f s, likely match (%d passes) %.1f s",
             instant, w.required_strikes, two_strikes)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    _use_bundled_models()
    log = _setup_logging()
    log.info("Model folders: OPENNSFW2_HOME=%s EASYOCR_MODULE_PATH=%s",
             os.environ.get("OPENNSFW2_HOME", "(default)"),
             os.environ.get("EASYOCR_MODULE_PATH", "(default)"))

    if "--self-test" in argv:
        return self_test()

    if sys.platform != "win32":
        print("Xclude's screen guard only runs on Windows.")
        return 1
    if _already_running():
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None, "Xclude is already running. Look for the X icon in the tray "
                  "(you may need to click the ^ arrow next to the clock).", APP_TITLE, 0x40)
        return 0

    from app_settings import migrate_old_settings, migrate_old_startup

    try:
        if migrate_old_settings():
            log.info("Moved settings over from the app's earlier name")
        if migrate_old_startup():
            log.info("Replaced the earlier name's start-with-Windows entry with Xclude's")
    except Exception:
        log.exception("Could not move over settings from the earlier name")

    log.info("Starting Xclude (%s)", "background" if "--background" in argv else "interactive")
    TrayApp(background="--background" in argv).run()
    return 0


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()  # the text reader's process starts this exe again
    sys.exit(main())
