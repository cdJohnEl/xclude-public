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

        from app_settings import load_settings

        self.log = logging.getLogger("xclude")
        self.background = background
        self.settings = load_settings()
        self.state = "loading"          # loading | on | paused | error
        self.watcher = None
        self.calls: "queue.Queue" = queue.Queue()  # work for the tkinter thread
        self.settings_window = None

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_TITLE)

        import pystray

        self.icon = pystray.Icon("xclude", make_icon_image("loading"), APP_TITLE + ": starting...",
                                 menu=self._menu(pystray))

    # ---- tray menu ----

    def _menu(self, pystray):
        from app_settings import is_startup_enabled

        item = pystray.MenuItem
        return pystray.Menu(
            item(lambda _: f"Status: {self._status_text()}", None, enabled=False),
            pystray.Menu.SEPARATOR,
            item(lambda _: "Resume" if self.state == "paused" else "Pause",
                 self._toggle_pause, default=True,
                 enabled=lambda _: self.state in ("on", "paused")),
            item("Settings...", lambda: self.calls.put(self._open_settings)),
            item("Start with Windows", self._toggle_startup,
                 checked=lambda _: is_startup_enabled()),
            item("Open log", self._open_log),
            pystray.Menu.SEPARATOR,
            item("Quit", lambda: self.calls.put(self.quit)),
        )

    def _status_text(self) -> str:
        return {"loading": "starting (loading models)", "on": "watching",
                "paused": "paused", "error": "stopped by an error, see log"}[self.state]

    def _set_state(self, state: str):
        self.state = state
        self.icon.icon = make_icon_image(state)
        self.icon.title = f"{APP_TITLE}: {self._status_text()}"
        self.icon.update_menu()

    def _toggle_pause(self, *_):
        if not self.watcher:
            return
        if self.state == "paused":
            self.watcher.resume()
            self.log.info("Resumed from the tray")
            self._set_state("on")
        else:
            self.watcher.pause()
            self.log.info("Paused from the tray")
            self._set_state("paused")

    def _toggle_startup(self, *_):
        from app_settings import is_startup_enabled, set_startup_enabled

        try:
            set_startup_enabled(not is_startup_enabled())
        except OSError:
            self.log.exception("Could not change the start-with-Windows setting")
        self.icon.update_menu()

    def _open_log(self, *_):
        from app_settings import data_dir, log_path

        path = log_path() if os.path.exists(log_path()) else data_dir()
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - opens in the default viewer
        else:
            subprocess.Popen(["xdg-open", path])

    def notify(self, message: str):
        try:
            self.icon.notify(message, APP_TITLE)
        except Exception:
            pass

    # ---- the guard thread ----

    def _run_guard(self):
        try:
            from screen_watcher import LocalScreenWatcher

            kw = self.settings.watcher_kwargs()
            extra = kw.pop("extra_protected_exes")
            self.watcher = LocalScreenWatcher(on_alert=None, **kw)
            if extra:
                self.watcher.update_settings(extra_protected_exes=extra)
            # Load the image model now, so "watching" really means watching.
            from PIL import Image
            self.watcher.engine.score_images([Image.new("RGB", (224, 224))])
            self._set_state("on")
            if not self.background:
                self.notify("Xclude is on. Right-click the X in the tray for options.")
            self.watcher.start()
        except Exception as exc:
            self.log.exception("The guard stopped because of an error")
            self._set_state("error")
            self.notify(f"Xclude stopped: {exc}. Open the log from the tray menu.")

    # ---- settings window (tkinter thread only) ----

    def _open_settings(self):
        if self.settings_window is not None:
            self.settings_window.window.lift()
            self.settings_window.window.focus_force()
            return
        from settings_window import SettingsWindow

        self.settings_window = SettingsWindow(self.root, self.settings, self._apply_settings,
                                              on_close=self._settings_closed)

    def _settings_closed(self):
        self.settings_window = None

    def _apply_settings(self, new_settings):
        from app_settings import save_settings

        self.settings = new_settings
        save_settings(new_settings)
        if self.watcher:
            kw = new_settings.watcher_kwargs()
            self.watcher.update_settings(**kw)
        self.log.info("Settings saved: %s", new_settings)

    # ---- lifecycle ----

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
        threading.Thread(target=self._run_guard, name="guard", daemon=True).start()
        self.root.after(150, self._pump)
        self.root.mainloop()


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
