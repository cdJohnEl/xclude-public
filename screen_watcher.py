"""Universal Screen Guard (Windows only).

Scans every monitor a few times a second. When explicit imagery or banned
text is found it acts on the window that shows it:

* browser  -> closes the active tab with Ctrl+W, but only once that browser is
              the focused window; if it can't be focused it is minimised instead
              (Ctrl+W is never sent to some other app that happens to have focus)
* any app  -> asks the window to close (WM_CLOSE), so the app can still offer
              to save work; a force-kill is used only when allow_force_kill is on,
              the image score is very high, and the window ignored the close
* text hit -> handled like the above, but never force-killed

Programs in SYSTEM_PROTECTED_EXES are never touched, and windows of
PROTECTED_APP_EXES (your terminal, editor, Task Manager) are never scanned.
"""
import os
import sys
import warnings

os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
warnings.filterwarnings("ignore", category=UserWarning)

import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, List, Optional, Sequence, Tuple

from PIL import Image

IS_WINDOWS = sys.platform == "win32"

log = logging.getLogger("xclude")

# The packaged app's own exe (e.g. Xclude.exe) must never be closed by the guard,
# or it would shut its own Settings window.
OWN_EXE = os.path.basename(sys.executable).lower() if getattr(sys, "frozen", False) else ""

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # Correct 64-bit signatures (HWND / HANDLE are pointer-sized).
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

WM_CLOSE = 0x0010
GA_ROOT = 2
SW_MINIMIZE = 6
VK_CONTROL = 0x11
VK_W = 0x57
KEYEVENTF_KEYUP = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001

BROWSER_EXES = {
    "brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe",
    "vivaldi.exe", "arc.exe", "librewolf.exe", "waterfox.exe", "yandex.exe",
}

# Never closed or killed: Windows itself would break, or many apps would die at once.
SYSTEM_PROTECTED_EXES = {
    "explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe",
    "svchost.exe", "smss.exe", "wininit.exe", "fontdrvhost.exe", "sihost.exe",
    "ctfmon.exe", "conhost.exe", "openconsole.exe", "runtimebroker.exe",
    "applicationframehost.exe",  # hosts every Store app window
    "shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchhost.exe",
    "searchapp.exe", "textinputhost.exe", "lockapp.exe", "logonui.exe",
    "taskmgr.exe", "python.exe", "pythonw.exe", "py.exe", "xclude.exe",
}

# Never scanned while they are the focused window (matched by program, not by
# title, so a web page can't skip the scan just by having "PowerShell" in its title).
PROTECTED_APP_EXES = {
    "code.exe", "windowsterminal.exe", "powershell.exe", "pwsh.exe", "cmd.exe",
    "taskmgr.exe", "antigravity.exe", "python.exe", "pythonw.exe", "xclude.exe",
}

# Region names whose "hit point" is the whole screen; those act on the focused window.
WHOLE_SCREEN_REGIONS = {"Full Screen", "Center Focus"}


@dataclass
class Region:
    name: str
    image: Image.Image
    hit_point: Optional[Tuple[int, int]]  # None = act on the foreground window
    box: Optional[Tuple[int, int, int, int]] = None  # crop box in the monitor's own pixels
    monitor: Optional[dict] = None


def redact(word: str) -> str:
    """'porn' -> 'p***'. Used in logs and toasts so the guard's own output can't
    be read back by OCR and trigger it again."""
    word = word.strip()
    if len(word) <= 1:
        return "*"
    return word[0] + "*" * (len(word) - 1)


def build_grid(
    full_img: Image.Image, monitor: dict, monitor_label: str = ""
) -> List[Region]:
    """Full frame + centre strip + a 3x3 grid, each with the screen point it covers."""
    w, h = full_img.size
    left, top = monitor["left"], monitor["top"]
    prefix = f"{monitor_label} " if monitor_label else ""

    regions = [
        Region(f"{prefix}Full Screen", full_img, None, (0, 0, w, h), monitor),
        Region(f"{prefix}Center Focus", full_img.crop((w // 4, 0, (3 * w) // 4, h)), None,
               (w // 4, 0, (3 * w) // 4, h), monitor),
    ]
    step_w, step_h = w // 3, h // 3
    for row in range(3):
        for col in range(3):
            x1, y1 = col * step_w, row * step_h
            x2, y2 = (col + 1) * step_w, (row + 1) * step_h
            regions.append(Region(
                f"{prefix}Zone[{row},{col}]",
                full_img.crop((x1, y1, x2, y2)),
                (left + (x1 + x2) // 2, top + (y1 + y2) // 2),
                (x1, y1, x2, y2),
                monitor,
            ))
    return regions


_YOUTUBE_TITLE = re.compile(r"(^|\s-\s)youtube(\s-\s[^-]+)?$")


def is_youtube_title(title: str) -> bool:
    """Browser tab titles for YouTube: "YouTube", "<video> - YouTube", and either one
    followed by the browser's name ("... - YouTube - Google Chrome")."""
    title = " ".join(title.strip().lower().split())
    return bool(_YOUTUBE_TITLE.search(title))


def view_boxes(box, width: int, height: int) -> List[Tuple[int, int, int, int]]:
    """Two reframings of a crop box: 1.5x bigger and 0.7x smaller, same centre,
    kept inside the screen."""
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    w, h = x2 - x1, y2 - y1
    out = []
    for f in (1.5, 0.7):
        hw, hh = w * f / 2, h * f / 2
        out.append((int(max(0, cx - hw)), int(max(0, cy - hh)),
                    int(min(width, cx + hw)), int(min(height, cy + hh))))
    return out


def confirm_views(fresh: float, views: Sequence[float], threshold: float) -> bool:
    """A match holds up if it is still there in a fresh capture and in at least
    two of the three reframed views (each allowed 10 points of slack)."""
    if fresh < threshold:
        return False
    return sum(v >= threshold - 0.10 for v in views) >= 2


def choose_action(
    exe_lower: str,
    is_browser_focused: bool,
    smart_browser_tabs: bool,
    is_own_process: bool = False,
) -> str:
    """Pure decision used by the guard (and the tests). Returns one of:
    'skip', 'ctrl_w', 'focus_then_ctrl_w', 'close'."""
    if is_own_process:
        return "skip"
    if not exe_lower or exe_lower in SYSTEM_PROTECTED_EXES or exe_lower in PROTECTED_APP_EXES:
        return "skip"
    if smart_browser_tabs and exe_lower in BROWSER_EXES:
        return "ctrl_w" if is_browser_focused else "focus_then_ctrl_w"
    return "close"


# ----------------------------- Win32 helpers -----------------------------

def send_ctrl_w():
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(VK_W, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(VK_W, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def root_window(hwnd) -> int:
    if not hwnd:
        return 0
    return user32.GetAncestor(hwnd, GA_ROOT) or hwnd


def hwnd_at_point(x: int, y: int) -> int:
    return root_window(user32.WindowFromPoint(wintypes.POINT(int(x), int(y))))


def foreground_hwnd() -> int:
    return root_window(user32.GetForegroundWindow())


def window_title(hwnd) -> str:
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def pid_and_exe(hwnd) -> Tuple[int, str]:
    """Process id and exe name for a window, without spawning tasklist."""
    if not hwnd:
        return 0, ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return 0, ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return pid.value, ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return pid.value, os.path.basename(buf.value)
        return pid.value, ""
    finally:
        kernel32.CloseHandle(handle)


def terminate_pid(pid: int) -> bool:
    """Kills one process (not its whole tree)."""
    if not pid or pid == os.getpid():
        return False
    handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not handle:
        return False
    try:
        return bool(kernel32.TerminateProcess(handle, 1))
    finally:
        kernel32.CloseHandle(handle)


# ------------------------------- the guard -------------------------------

class LocalScreenWatcher:
    def __init__(
        self,
        visual_threshold: float = 0.85,
        instant_threshold: float = 0.93,
        required_strikes: int = 2,
        scan_interval_sec: float = 0.4,
        ocr_every_n_ticks: int = 4,
        smart_browser_tabs: bool = True,
        allow_force_kill: bool = False,
        protected_exes: Optional[Iterable[str]] = None,
        protected_titles: Optional[Sequence[str]] = None,
        all_monitors: bool = True,
        save_evidence: bool = False,
        evidence_dir: str = "flagged_captures",
        show_toasts: bool = True,
        skip_youtube: bool = True,
        on_alert=None,
    ):
        if not IS_WINDOWS:
            raise RuntimeError("The screen guard uses the Windows API and only runs on Windows.")

        import mss  # Windows-side imports kept here so the module imports anywhere
        import opennsfw2 as n2
        from moderator import ContentModerationEngine

        self._mss = mss
        self._n2 = n2
        # Screen text is small, so OCR runs at up to 1920 px wide (not 640).
        self.engine = ContentModerationEngine(visual_threshold=visual_threshold, ocr_max_width=1920)
        self.visual_threshold = visual_threshold
        self.instant_threshold = instant_threshold
        self.required_strikes = required_strikes
        self.scan_interval_sec = scan_interval_sec
        self.ocr_every_n_ticks = max(1, ocr_every_n_ticks)
        self.smart_browser_tabs = smart_browser_tabs
        self.allow_force_kill = allow_force_kill
        self.protected_exes = {e.lower() for e in (protected_exes or PROTECTED_APP_EXES)}
        if OWN_EXE:
            self.protected_exes.add(OWN_EXE)
        # Exact window titles to skip (e.g. the Streamlit tester tab). Exact match only,
        # so a page can't hide by merely containing one of these words.
        self.protected_titles = {t.lower() for t in (protected_titles or [])}
        self.all_monitors = all_monitors
        self.save_evidence = save_evidence
        self.evidence_dir = evidence_dir
        self.show_toasts = show_toasts
        self.skip_youtube = skip_youtube
        self.on_alert = on_alert  # optional callback(reason, result), used by the tray app

        self._stop_event = threading.Event()
        self._paused = threading.Event()
        self._respond_lock = threading.Lock()
        self.temp_exempt_exes = {}   # exe -> unix time the pass ends (set by the tray app)
        self.last_target_exe = ""
        self.last_alert_time = 0.0
        self.cooldown_sec = 2.0
        self.consecutive_hits = 0

        if self.save_evidence:
            os.makedirs(self.evidence_dir, exist_ok=True)

    # ---- control (safe to call from another thread) ----

    def stop(self):
        self._stop_event.set()

    def pause(self):
        self._paused.set()
        self.consecutive_hits = 0

    def resume(self):
        self._paused.clear()

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def update_settings(self, **settings):
        """Changes settings while running, without reloading the models."""
        for key in ("visual_threshold", "instant_threshold", "required_strikes",
                    "scan_interval_sec", "smart_browser_tabs", "allow_force_kill",
                    "all_monitors", "show_toasts", "save_evidence", "evidence_dir",
                    "skip_youtube"):
            if key in settings:
                setattr(self, key, settings[key])
        if "ocr_every_n_ticks" in settings:
            self.ocr_every_n_ticks = max(1, int(settings["ocr_every_n_ticks"]))
        if "extra_protected_exes" in settings:
            self.protected_exes = (
                {e.lower() for e in PROTECTED_APP_EXES}
                | {e.strip().lower() for e in settings["extra_protected_exes"] if e.strip()}
                | ({OWN_EXE} if OWN_EXE else set())
            )
        self.engine.visual_threshold = self.visual_threshold
        if self.save_evidence:
            os.makedirs(self.evidence_dir, exist_ok=True)
        self.consecutive_hits = 0

    # ---- helpers ----

    def _is_protected_hwnd(self, hwnd) -> bool:
        pid, exe = pid_and_exe(hwnd)
        exe_l = exe.lower()
        if pid == os.getpid() or exe_l in self.protected_exes:
            return True
        # Wrong-close passes (never browsers; see commitment.py).
        until = self.temp_exempt_exes.get(exe_l)
        if until and until > time.time() and exe_l not in BROWSER_EXES:
            return True
        title = window_title(hwnd).strip().lower()
        if self.skip_youtube and exe_l in BROWSER_EXES and is_youtube_title(title):
            return True
        # Browsers append " - Google Chrome" etc., so compare the part before that.
        return any(title == t or title.startswith(t + " - ") for t in self.protected_titles)

    def _capture(self, sct) -> List[Tuple[Image.Image, dict, str]]:
        monitors = sct.monitors[1:] if self.all_monitors else sct.monitors[1:2]
        shots = []
        for i, mon in enumerate(monitors, start=1):
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            shots.append((img, mon, f"Mon{i}" if len(monitors) > 1 else ""))
        return shots

    def _wait_closed(self, hwnd, timeout: float = 1.5) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if not user32.IsWindow(hwnd):
                return True
            time.sleep(0.1)
        return not user32.IsWindow(hwnd)

    def _enforce(self, hit_point: Optional[Tuple[int, int]], score: float, from_text: bool) -> str:
        fg = foreground_hwnd()
        target = hwnd_at_point(*hit_point) if hit_point else fg
        target = target or fg
        pid, exe = pid_and_exe(target)
        exe_lower = exe.lower()

        # If the zone landed on the desktop or taskbar (explorer.exe), fall back
        # to the focused window, which is what the user is looking at.
        if (not exe_lower or exe_lower == "explorer.exe") and fg and fg != target:
            target, (pid, exe) = fg, pid_and_exe(fg)
            exe_lower = exe.lower()
        self.last_target_exe = exe_lower

        if self._is_protected_hwnd(target):
            return f"Skipped ({exe or 'protected window'})"

        action = choose_action(exe_lower, target == fg, self.smart_browser_tabs,
                               is_own_process=(pid == os.getpid()))
        if action == "skip":
            return f"Skipped protected process ({exe or 'unknown'})"

        if action == "focus_then_ctrl_w":
            user32.SetForegroundWindow(target)
            time.sleep(0.15)
            if foreground_hwnd() != target:
                # Windows refused to focus it: hide it rather than send Ctrl+W elsewhere.
                user32.ShowWindow(target, SW_MINIMIZE)
                return f"Minimised browser ({exe})"
            action = "ctrl_w"

        if action == "ctrl_w":
            if foreground_hwnd() != target:  # final safety check right before the keypress
                user32.ShowWindow(target, SW_MINIMIZE)
                return f"Minimised browser ({exe})"
            send_ctrl_w()
            return f"Closed active browser tab ({exe})"

        # action == "close": polite close first, so the app can ask to save work.
        user32.PostMessageW(target, WM_CLOSE, 0, 0)
        if self._wait_closed(target):
            return f"Closed window ({exe})"

        if self.allow_force_kill and not from_text and score >= self.instant_threshold:
            if terminate_pid(pid):
                return f"Force-closed app ({exe})"
        user32.ShowWindow(target, SW_MINIMIZE)
        return f"Minimised window ({exe})"

    def _respond(self, reason: str, hit_point, score: float, from_text: bool, img: Image.Image):
        with self._respond_lock:  # the image and text threads can both get here
            self._respond_locked(reason, hit_point, score, from_text, img)

    def _respond_locked(self, reason: str, hit_point, score: float, from_text: bool,
                        img: Optional[Image.Image]):
        now = time.time()
        if now - self.last_alert_time < self.cooldown_sec:
            return
        self.last_alert_time = now
        self.consecutive_hits = 0

        self.last_target_exe = ""
        result = self._enforce(hit_point, score, from_text)
        log.warning("ALERT | %s | Action: %s", reason, result)
        if self.on_alert:
            try:
                self.on_alert({"reason": reason, "result": result, "exe": self.last_target_exe,
                               "from_text": from_text,
                               "browser": self.last_target_exe in BROWSER_EXES,
                               "acted": not result.startswith("Skipped")})
            except Exception:
                log.exception("on_alert callback failed")

        if self.save_evidence:
            if img is None:
                from PIL import ImageGrab
                img = ImageGrab.grab(all_screens=True)
            img.save(os.path.join(self.evidence_dir, datetime.now().strftime("flag_%Y%m%d_%H%M%S.jpg")))

        if self.show_toasts:
            try:
                from winotify import Notification, audio

                toast = Notification(
                    app_id="Xclude", title="Content blocked", msg=result, duration="short"
                )
                toast.set_audio(audio.Default, loop=False)
                toast.show()
            except Exception:
                pass

    # ---- main loop ----

    def _scan_images_once(self, sct) -> Tuple[float, Optional[Region], List]:
        """One image pass over every monitor: capture, cut into regions, score them."""
        shots = self._capture(sct)
        regions: List[Region] = []
        for img, mon, label in shots:
            regions.extend(build_grid(img, mon, label))
        scores = self.engine.score_images([r.image for r in regions])
        best = max(range(len(scores)), key=lambda i: float(scores[i]))
        return float(scores[best]), regions[best], shots

    def _recheck(self, sct, region: Region) -> float:
        """Scores a fresh capture of just one region: about 0.1 s instead of a full pass.
        Used to confirm a likely match at once instead of waiting for the next pass."""
        raw = sct.grab(region.monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        return self.engine.score_images([img.crop(region.box)])[0]

    def _second_look(self, sct, region: Region) -> Tuple[bool, float, List[float]]:
        """A fresh capture of the region plus three views of it: zoomed out, zoomed in
        and mirrored. Real explicit content scores high in most of them; a false alarm
        (a face close-up, skin-coloured scenery, a crop that cuts an image oddly) rarely
        holds up once the framing changes. About 0.15 s.
        Returns (confirmed, fresh score, view scores)."""
        if not (region.box and region.monitor):
            return True, 1.0, []
        raw = sct.grab(region.monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        crops = [img.crop(region.box)]
        crops += [img.crop(b) for b in view_boxes(region.box, img.width, img.height)]
        crops.append(crops[0].transpose(Image.Transpose.FLIP_LEFT_RIGHT))
        scores = self.engine.score_images(crops)
        fresh, views = scores[0], scores[1:]
        return confirm_views(fresh, views, self.visual_threshold), fresh, views

    def measure_scan_seconds(self, runs: int = 8) -> List[float]:
        """Times full image passes (used by the self-test). Returns each pass in seconds."""
        times = []
        with self._mss.MSS() as sct:
            self._scan_images_once(sct)  # warm-up
            for _ in range(runs):
                t = time.perf_counter()
                self._scan_images_once(sct)
                times.append(time.perf_counter() - t)
        return times

    def _note_rejected(self, region, first, fresh, views_txt):
        """Logs (at most every 10 s) a match that didn't hold up, for tuning."""
        now = time.time()
        if now - getattr(self, "_last_reject_log", 0) > 10:
            self._last_reject_log = now
            log.info("Not blocked: %s scored %.0f%%, but not on a second look (now %.0f%%, views %s)",
                     region.name, first * 100, fresh * 100, views_txt)

    def _monitors(self, sct) -> List[Tuple[dict, str]]:
        monitors = sct.monitors[1:] if self.all_monitors else sct.monitors[1:2]
        return [(m, f"Mon{i}" if len(monitors) > 1 else "") for i, m in enumerate(monitors, start=1)]

    def _start_text_reader(self):
        """The text reader runs in its own low-priority process (see ocr_worker.py).
        Falls back to reading text in this process if that can't start."""
        try:
            from ocr_worker import OcrWorker

            worker = OcrWorker(ocr_max_width=self.engine.ocr_max_width)
            log.info("Text reader running in a low-priority background process")
            return worker
        except Exception:
            log.exception("Text reader process didn't start; reading text in-process instead")
            return None

    def _text_loop(self):
        """Checks on-screen text every second or so, separately from the image checks.

        A word must be found on `required_strikes` text checks in a row (at least 2)
        before anything is closed, so one misread or a word that flashes past doesn't
        close a tab."""
        worker = self._start_text_reader()
        streak: dict = {}   # term -> text checks in a row it was seen
        failures = 0
        try:
            while not self._stop_event.is_set():
                try:
                    with self._mss.MSS() as sct:
                        while not self._stop_event.is_set():
                            loop_start = time.time()
                            interval = max(1.0, self.scan_interval_sec * self.ocr_every_n_ticks)
                            if self._paused.is_set() or self._is_protected_hwnd(foreground_hwnd()):
                                streak.clear()
                            else:
                                streak = self._text_check_once(sct, worker, streak)
                            failures = 0
                            self._stop_event.wait(max(0.1, interval - (time.time() - loop_start)))
                except Exception:
                    failures += 1
                    if failures <= 3 or failures % 30 == 0:
                        log.exception("Text check failed (%d in a row); trying again", failures)
                    self._stop_event.wait(min(10.0, 1.0 * failures))
        finally:
            if worker is not None:
                worker.close()

    def _text_check_once(self, sct, worker, streak: dict) -> dict:
        mons = self._monitors(sct)
        if worker is not None and worker.alive:
            all_hits = worker.scan([m for m, _ in mons])
        else:
            all_hits = [self.engine.locate_banned_text(img) for img, _, _ in self._capture(sct)]
        needed = max(2, int(self.required_strikes))
        seen = {}
        for (mon, label), hits in zip(mons, all_hits):
            for term, pt in hits:
                if term not in seen:
                    seen[term] = (mon, label, pt)
        streak = {t: streak.get(t, 0) + 1 for t in seen}
        ready = [t for t, n in streak.items() if n >= needed]
        if ready:
            term = ready[0]
            mon, label, pt = seen[term]
            # Act on the window under the word, not the screen centre.
            point = (mon["left"] + pt[0], mon["top"] + pt[1]) if pt else None
            shown = ", ".join(sorted(redact(t) for t in ready))
            self._respond(f"Text {shown} ({streak[term]}x) {label}".strip(), point, 0.0, True, None)
            streak = {}
        elif seen:
            log.info("Text %s seen once; closing only if it's still there on the next check",
                     ", ".join(sorted(redact(t) for t in seen)))
        return streak

    def start(self):
        log.info("Screen guard active.")
        log.info(
            f"Threshold {self.visual_threshold:.0%} (instant {self.instant_threshold:.0%}) | "
            f"strikes {self.required_strikes} | monitors: {'all' if self.all_monitors else 'primary'} | "
            f"force-kill: {'on' if self.allow_force_kill else 'off'}"
        )
        log.info("Not scanned while focused: %s", ", ".join(sorted(self.protected_exes)))

        threading.Thread(target=self._text_loop, name="text-check", daemon=True).start()

        self._image_failures = 0
        while not self._stop_event.is_set():
            try:
                self._image_loop()
                break  # stopped normally
            except KeyboardInterrupt:
                break
            except Exception:
                # e.g. mss "BitBlt failed" while the lock screen or a UAC prompt is up.
                self._image_failures += 1
                n = self._image_failures
                if n <= 3 or n % 30 == 0:
                    log.exception("Screen capture failed (%d in a row); trying again", n)
                self._stop_event.wait(min(10.0, 1.0 * n))
        log.info("Screen guard stopped.")

    def _image_loop(self):
        with self._mss.MSS() as sct:
            if True:  # (keeps the loop body's indentation)
                while not self._stop_event.is_set():
                    loop_start = time.time()

                    if self._paused.is_set():
                        self._stop_event.wait(0.5)
                        continue

                    if self._is_protected_hwnd(foreground_hwnd()):
                        self.consecutive_hits = 0
                        self._stop_event.wait(self.scan_interval_sec)
                        continue

                    best_score, region, shots = self._scan_images_once(sct)
                    self._image_failures = 0
                    evidence = shots[0][0]

                    if best_score >= self.visual_threshold:
                        # Second look straight away (about 0.15 s): fresh capture + reframed views.
                        ok, fresh, views = self._second_look(sct, region)
                        hits = 2 if ok else 0
                        score = fresh
                        instant = ok and best_score >= self.instant_threshold
                        # Stricter settings (3+ checks in a row) add plain re-checks.
                        while ok and not instant and hits < self.required_strikes:
                            self._stop_event.wait(0.05)
                            score = self._recheck(sct, region)
                            if score < self.visual_threshold:
                                break
                            hits += 1
                        views_txt = "/".join(f"{v:.0%}" for v in views)
                        if instant or (ok and hits >= self.required_strikes):
                            self._respond(f"Visual {best_score:.1%} ({region.name}, views {views_txt})",
                                          region.hit_point, max(best_score, fresh), False, evidence)
                        else:
                            self._note_rejected(region, best_score, fresh, views_txt)
                    else:
                        self.consecutive_hits = 0

                    self._stop_event.wait(max(0.05, self.scan_interval_sec - (time.time() - loop_start)))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    print("Press Ctrl+C here to stop. (The installed app runs from the tray instead.)")
    LocalScreenWatcher(
        visual_threshold=0.85,
        instant_threshold=0.93,
        required_strikes=2,
        scan_interval_sec=0.4,
        ocr_every_n_ticks=4,
        smart_browser_tabs=True,
        allow_force_kill=False,
        protected_titles=["AI 18+ Content Moderation Shield"],
        save_evidence=False,
    ).start()
