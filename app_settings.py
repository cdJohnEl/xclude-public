"""Settings, folders and the "Start with Windows" switch for the tray app.

Settings live in %APPDATA%\\Xclude\\settings.json; the log and saved captures
in %LOCALAPPDATA%\\Xclude. Everything here imports on any OS so it can be tested.
"""
import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from typing import List

APP_NAME = "Xclude"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = APP_NAME  # same value name the installer writes


def _base_dir(env_var: str) -> str:
    root = os.environ.get(env_var) or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(root, APP_NAME)


def config_dir() -> str:
    return _base_dir("APPDATA")


def data_dir() -> str:
    return _base_dir("LOCALAPPDATA")


def settings_path() -> str:
    return os.path.join(config_dir(), "settings.json")


def state_path() -> str:
    """Pending requests, pauses and passes (see commitment.py)."""
    return os.path.join(config_dir(), "state.json")


def log_path() -> str:
    return os.path.join(data_dir(), "xclude.log")


WAIT_CHOICES_HOURS = (2, 8, 24)   # 2 hours is the shortest wait offered

DEFAULT_NEXT_STEPS = (
    "Go for a short walk",
    "Drink a glass of water",
    "Text or call a friend",
    "Step outside for five minutes",
    "Do ten push-ups or squats",
    "Take five slow breaths",
)

WATCHER_KEYS = ("visual_threshold", "instant_threshold", "required_strikes", "scan_interval_sec",
                "ocr_every_n_ticks", "smart_browser_tabs", "allow_force_kill", "all_monitors",
                "show_toasts", "save_evidence", "skip_youtube")


@dataclass
class Settings:
    visual_threshold: float = 0.85     # block after `required_strikes` scans at or above this
    instant_threshold: float = 0.93    # block at once at or above this
    required_strikes: int = 2
    scan_interval_sec: float = 0.4
    ocr_every_n_ticks: int = 4         # text check on every Nth scan (OCR is slow)
    smart_browser_tabs: bool = True    # close just the tab in browsers
    allow_force_kill: bool = False
    all_monitors: bool = True
    show_toasts: bool = True
    save_evidence: bool = False
    extra_protected_exes: List[str] = field(default_factory=list)
    skip_youtube: bool = True          # don't scan YouTube tabs (too many wrong closes)

    # Commitment features
    unlock_wait_hours: int = 2         # wait before pausing, quitting, removing or loosening
    note_to_self: str = ""             # shown after each close
    next_steps: List[str] = field(default_factory=lambda: list(DEFAULT_NEXT_STEPS))
    show_after_close: bool = True      # the "after a close" card
    schedules: List[dict] = field(default_factory=list)  # planned pauses, see commitment.py
    first_run_done: bool = False

    def clamp(self) -> "Settings":
        """Keeps hand-edited or out-of-range values usable."""
        self.visual_threshold = min(0.99, max(0.50, float(self.visual_threshold)))
        self.instant_threshold = min(0.999, max(self.visual_threshold, float(self.instant_threshold)))
        self.required_strikes = min(10, max(1, int(self.required_strikes)))
        self.scan_interval_sec = min(5.0, max(0.2, float(self.scan_interval_sec)))
        self.ocr_every_n_ticks = min(50, max(1, int(self.ocr_every_n_ticks)))
        self.extra_protected_exes = sorted(
            {str(e).strip().lower() for e in self.extra_protected_exes if str(e).strip()}
        )
        try:
            hours = int(self.unlock_wait_hours)
        except (TypeError, ValueError):
            hours = WAIT_CHOICES_HOURS[0]
        # Never shorter than the minimum; otherwise the nearest offered choice at or above.
        self.unlock_wait_hours = next((h for h in WAIT_CHOICES_HOURS if h >= hours),
                                      WAIT_CHOICES_HOURS[-1])
        self.note_to_self = str(self.note_to_self or "")[:500]
        self.next_steps = [str(x).strip()[:80] for x in (self.next_steps or []) if str(x).strip()][:12]
        from commitment import clean_schedules

        self.schedules = clean_schedules(self.schedules)
        return self

    def watcher_kwargs(self) -> dict:
        """Only the settings the screen guard itself takes."""
        d = {k: getattr(self, k) for k in WATCHER_KEYS}
        d["evidence_dir"] = os.path.join(data_dir(), "flagged_captures")
        return d


def load_settings(path: str = None) -> Settings:
    path = path or settings_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return Settings()
    known = {f.name for f in fields(Settings)}
    try:
        return Settings(**{k: v for k, v in raw.items() if k in known}).clamp()
    except (TypeError, ValueError):
        return Settings()


def save_settings(settings: Settings, path: str = None) -> None:
    path = path or settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(asdict(settings.clamp()), f, indent=2)
    os.replace(tmp, path)


# ----------------------------- start with Windows -----------------------------

def startup_command() -> str:
    """What Windows runs at sign-in: the installed exe, or pythonw + this script."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        exe = exe[: -len("python.exe")] + "pythonw.exe"
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "xclude_app.py")
    return f'"{exe}" "{script}" --background'


def is_startup_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_startup_enabled(enabled: bool) -> None:
    if sys.platform != "win32":
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


# ------------------------- moving over from old names -------------------------

OLD_APP_NAMES = ("Shieldly", "NSFW Ban")  # earlier names of this app


def migrate_old_settings(appdata_root: str = None) -> bool:
    """Copies settings.json from an earlier name's folder if Xclude has none yet.
    Returns True when something was copied."""
    root = appdata_root or os.path.dirname(config_dir())
    new = os.path.join(root, APP_NAME, "settings.json")
    if os.path.exists(new):
        return False
    for old_name in OLD_APP_NAMES:
        old = os.path.join(root, old_name, "settings.json")
        if os.path.isfile(old):
            save_settings(load_settings(old), new)
            import shutil

            shutil.rmtree(os.path.dirname(old), ignore_errors=True)  # don't leave it behind
            return True
    return False


def migrate_old_startup() -> bool:
    """Removes start-with-Windows entries left by earlier names. If one was on,
    Xclude's own entry is switched on instead. Returns True if one was found."""
    if sys.platform != "win32":
        return False
    import winreg

    found = False
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        for old_name in OLD_APP_NAMES:
            try:
                winreg.QueryValueEx(key, old_name)
            except OSError:
                continue
            found = True
            try:
                winreg.DeleteValue(key, old_name)
            except OSError:
                pass
    if found:
        set_startup_enabled(True)
    return found
