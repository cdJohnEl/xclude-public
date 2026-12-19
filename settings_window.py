"""The Settings window (tkinter). Opened from the tray menu."""
import os
import sys
import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk

from app_settings import Settings, data_dir, is_startup_enabled, set_startup_enabled

# Xclude "Dawn" palette
INK, INK_2, SURFACE = "#14100D", "#1A1511", "#221B16"
CREAM, MUTED = "#F7F1E8", "#B5A797"
AMBER, AMBER_HOVER, ON_AMBER = "#F5A524", "#F8B84E", "#2A1700"
FONT = ("Segoe UI", 10)


def _apply_theme(window: tk.Toplevel) -> None:
    style = ttk.Style(window)
    style.theme_use("clam")  # the only built-in theme that takes custom colours everywhere
    window.configure(background=INK)
    style.configure(".", background=INK, foreground=CREAM, font=FONT,
                    fieldbackground=SURFACE, bordercolor=SURFACE, lightcolor=SURFACE,
                    darkcolor=SURFACE, troughcolor=INK_2, focuscolor=AMBER,
                    selectbackground=AMBER, selectforeground=ON_AMBER, insertcolor=CREAM)
    style.configure("TFrame", background=INK)
    style.configure("TLabel", background=INK, foreground=CREAM)
    style.configure("Heading.TLabel", foreground=AMBER, font=("Segoe UI Semibold", 11))
    style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Value.TLabel", foreground=AMBER)
    style.configure("TCheckbutton", background=INK, foreground=CREAM, indicatorbackground=SURFACE,
                    indicatorforeground=AMBER)
    style.map("TCheckbutton", background=[("active", INK)],
              indicatorbackground=[("selected", SURFACE), ("active", INK_2)])
    style.configure("Horizontal.TScale", background=AMBER, troughcolor=SURFACE)
    style.map("Horizontal.TScale", background=[("active", AMBER_HOVER)])
    style.configure("TEntry", foreground=CREAM, fieldbackground=SURFACE, padding=4)
    style.configure("TSpinbox", foreground=CREAM, fieldbackground=SURFACE, arrowcolor=CREAM,
                    background=SURFACE, padding=3)
    style.configure("TButton", background=SURFACE, foreground=CREAM, padding=(12, 6),
                    borderwidth=0, focusthickness=0)
    style.map("TButton", background=[("active", INK_2)])
    style.configure("Primary.TButton", background=AMBER, foreground=ON_AMBER,
                    font=("Segoe UI Semibold", 10))
    style.map("Primary.TButton", background=[("active", AMBER_HOVER)])


class SettingsWindow:
    def __init__(self, root: tk.Tk, settings: Settings, on_save, on_close):
        self.settings = settings
        self.on_save = on_save
        self.on_close = on_close

        w = self.window = tk.Toplevel(root)
        w.title("Xclude Settings")
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.attributes("-topmost", True)
        _apply_theme(w)
        try:
            from PIL import ImageTk

            from brand_icons import logo

            self._icon = ImageTk.PhotoImage(logo(32))  # kept: Tk drops unreferenced images
            w.iconphoto(False, self._icon)
        except Exception:
            pass

        frame = ttk.Frame(w, padding=20)
        frame.grid(sticky="nsew")
        self.vars = {}
        row = 0

        def heading(text):
            nonlocal row
            ttk.Label(frame, text=text, style="Heading.TLabel").grid(
                row=row, column=0, columnspan=3, sticky="w", pady=(10 if row else 0, 4))
            row += 1

        def percent_slider(key, label, low, high):
            nonlocal row
            var = tk.DoubleVar(value=round(getattr(settings, key) * 100))
            shown = ttk.Label(frame, width=5, style="Value.TLabel")
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w")
            scale = ttk.Scale(frame, from_=low, to=high, variable=var, length=220,
                              command=lambda v: shown.config(text=f"{float(v):.0f} %"))
            scale.grid(row=row, column=1, padx=8)
            shown.grid(row=row, column=2, sticky="w")
            shown.config(text=f"{var.get():.0f} %")
            self.vars[key] = ("percent", var)
            row += 1

        def spin(key, label, low, high, step, kind=int):
            nonlocal row
            var = tk.StringVar(value=str(getattr(settings, key)))
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w")
            ttk.Spinbox(frame, from_=low, to=high, increment=step, textvariable=var, width=8).grid(
                row=row, column=1, sticky="w", padx=8)
            self.vars[key] = (kind, var)
            row += 1

        def check(key, label, value=None):
            nonlocal row
            var = tk.BooleanVar(value=getattr(settings, key) if value is None else value)
            ttk.Checkbutton(frame, text=label, variable=var).grid(
                row=row, column=0, columnspan=3, sticky="w")
            self.vars[key] = ("bool", var)
            row += 1

        heading("Detection")
        percent_slider("visual_threshold", "Block when the image score is at least", 50, 99)
        percent_slider("instant_threshold", "Block at once (no second look) at", 60, 99)
        spin("required_strikes", "Scans in a row needed to block", 1, 10, 1)
        spin("scan_interval_sec", "Seconds between scans", 0.2, 5.0, 0.1, float)
        spin("ocr_every_n_ticks", "Check on-screen text every N scans", 1, 50, 1)

        heading("What to do")
        check("smart_browser_tabs", "In browsers, close just the tab (Ctrl+W)")
        check("allow_force_kill", "Force-close apps that ignore the close request (very sure matches only)")
        check("all_monitors", "Watch every monitor (off = main monitor only)")
        check("show_toasts", "Show a notification when something is blocked")
        check("save_evidence", "Save a screenshot of each block (stays on this PC)")

        heading("Never scan these programs while they are in front")
        ttk.Label(frame, text="Program file names, comma separated, e.g. photoshop.exe, obs64.exe",
                  style="Muted.TLabel").grid(row=row, column=0, columnspan=3, sticky="w")
        row += 1
        exes = tk.StringVar(value=", ".join(settings.extra_protected_exes))
        ttk.Entry(frame, textvariable=exes, width=60).grid(row=row, column=0, columnspan=3, sticky="we")
        self.vars["extra_protected_exes"] = ("list", exes)
        row += 1

        heading("Windows")
        self.startup_var = tk.BooleanVar(value=is_startup_enabled())
        ttk.Checkbutton(frame, text="Start Xclude when I sign in to Windows",
                        variable=self.startup_var).grid(row=row, column=0, columnspan=3, sticky="w")
        row += 1

        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="Open captures folder", command=self._open_captures).pack(side="left", padx=4)
        ttk.Button(buttons, text="Defaults", command=self._defaults).pack(side="left", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="left", padx=4)
        ttk.Button(buttons, text="Save", command=self.save, style="Primary.TButton").pack(side="left", padx=4)

        w.update_idletasks()
        x = (w.winfo_screenwidth() - w.winfo_width()) // 2
        y = (w.winfo_screenheight() - w.winfo_height()) // 3
        w.geometry(f"+{x}+{y}")
        w.focus_force()

    def _collect(self) -> Settings:
        values = {}
        for key, (kind, var) in self.vars.items():
            raw = var.get()
            if kind == "percent":
                values[key] = round(float(raw)) / 100
            elif kind == "bool":
                values[key] = bool(raw)
            elif kind == "list":
                values[key] = [p for p in (s.strip() for s in raw.split(",")) if p]
            else:
                values[key] = kind(raw)
        return replace(self.settings, **values).clamp()

    def _defaults(self):
        defaults = Settings()
        for key, (kind, var) in self.vars.items():
            value = getattr(defaults, key)
            if kind == "percent":
                var.set(round(value * 100))
            elif kind == "list":
                var.set(", ".join(value))
            else:
                var.set(value)

    def _open_captures(self):
        path = os.path.join(data_dir(), "flagged_captures")
        os.makedirs(path, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606

    def save(self):
        try:
            new = self._collect()
        except (TypeError, ValueError):
            messagebox.showerror("Xclude", "One of the numbers isn't valid.", parent=self.window)
            return
        try:
            set_startup_enabled(self.startup_var.get())
        except OSError as exc:
            messagebox.showwarning("Xclude", f"Couldn't change start-up: {exc}", parent=self.window)
        self.on_save(new)
        self.close()

    def close(self):
        self.window.destroy()
        self.on_close()
