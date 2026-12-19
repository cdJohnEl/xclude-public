"""The Settings window (tkinter). Opened from the tray menu."""
import os
import sys
import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk

from app_settings import Settings, data_dir, is_startup_enabled, set_startup_enabled


class SettingsWindow:
    def __init__(self, root: tk.Tk, settings: Settings, on_save, on_close):
        self.settings = settings
        self.on_save = on_save
        self.on_close = on_close

        w = self.window = tk.Toplevel(root)
        w.title("NSFW Ban Settings")
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.attributes("-topmost", True)

        frame = ttk.Frame(w, padding=16)
        frame.grid(sticky="nsew")
        self.vars = {}
        row = 0

        def heading(text):
            nonlocal row
            ttk.Label(frame, text=text, font=("Segoe UI", 10, "bold")).grid(
                row=row, column=0, columnspan=3, sticky="w", pady=(10 if row else 0, 4))
            row += 1

        def percent_slider(key, label, low, high):
            nonlocal row
            var = tk.DoubleVar(value=round(getattr(settings, key) * 100))
            shown = ttk.Label(frame, width=5)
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
                  foreground="#555").grid(row=row, column=0, columnspan=3, sticky="w")
        row += 1
        exes = tk.StringVar(value=", ".join(settings.extra_protected_exes))
        ttk.Entry(frame, textvariable=exes, width=60).grid(row=row, column=0, columnspan=3, sticky="we")
        self.vars["extra_protected_exes"] = ("list", exes)
        row += 1

        heading("Windows")
        self.startup_var = tk.BooleanVar(value=is_startup_enabled())
        ttk.Checkbutton(frame, text="Start NSFW Ban when I sign in to Windows",
                        variable=self.startup_var).grid(row=row, column=0, columnspan=3, sticky="w")
        row += 1

        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="Open captures folder", command=self._open_captures).pack(side="left", padx=4)
        ttk.Button(buttons, text="Defaults", command=self._defaults).pack(side="left", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="left", padx=4)
        ttk.Button(buttons, text="Save", command=self.save).pack(side="left", padx=4)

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
            messagebox.showerror("NSFW Ban", "One of the numbers isn't valid.", parent=self.window)
            return
        try:
            set_startup_enabled(self.startup_var.get())
        except OSError as exc:
            messagebox.showwarning("NSFW Ban", f"Couldn't change start-up: {exc}", parent=self.window)
        self.on_save(new)
        self.close()

    def close(self):
        self.window.destroy()
        self.on_close()
