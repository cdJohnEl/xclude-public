"""The Settings window (tkinter). Opened from the tray menu.

Saving goes through the Controller: tighter changes apply at once, looser ones wait.
"""
import os
import sys
import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk

from app_settings import WAIT_CHOICES_HOURS, Settings, data_dir, log_path
from commitment import describe_fields, describe_schedule, fmt_time
from ui_theme import centre, listbox, new_window, text_widget

KIND_NAMES = {"pause": "Pause", "quit": "Quit", "settings": "Looser settings",
              "uninstall": "Remove Xclude"}


def folder_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


class SettingsWindow:
    def __init__(self, root: tk.Tk, controller, on_saved, on_close, wipe_data, on_request_action):
        self.c = controller
        self.settings = controller.settings
        self.on_saved = on_saved
        self.on_close = on_close
        self.wipe_data = wipe_data
        self.on_request_action = on_request_action  # (kind, "cancel" | "use") -> None
        self.root = root

        w = self.window = new_window(root, "Xclude Settings")
        w.protocol("WM_DELETE_WINDOW", self.close)

        outer = ttk.Frame(w, padding=(16, 14, 16, 16))
        outer.grid(sticky="nsew")
        nb = ttk.Notebook(outer)
        nb.grid(row=0, column=0, sticky="nsew")
        self.vars = {}
        self._build_protection(self._tab(nb, "Protection"))
        self._build_waits(self._tab(nb, "Waits and pauses"))
        self._build_after_close(self._tab(nb, "After a close"))
        self._build_data(self._tab(nb, "Your data"))

        footer = ttk.Frame(outer)
        footer.grid(row=1, column=0, sticky="we", pady=(14, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, text="Tighter settings apply at once.\nLooser ones wait "
                               f"{self.settings.unlock_wait_hours} hours.",
                  style="Muted.TLabel", justify="left").grid(row=0, column=0, sticky="w")
        ttk.Button(footer, text="Defaults", command=self._defaults).grid(row=0, column=1, padx=4)
        ttk.Button(footer, text="Cancel", command=self.close).grid(row=0, column=2, padx=4)
        ttk.Button(footer, text="Save", command=self.save, style="Primary.TButton").grid(row=0, column=3, padx=(4, 0))

        centre(w)
        w.focus_force()

    # ---------------------------------------------------------------- tabs

    def _tab(self, nb, title):
        f = ttk.Frame(nb, padding=18)
        nb.add(f, text=title)
        f.row = 0
        return f

    def _heading(self, f, text, first=False):
        ttk.Label(f, text=text, style="Heading.TLabel").grid(
            row=f.row, column=0, columnspan=3, sticky="w", pady=(0 if first else 12, 4))
        f.row += 1

    def _note(self, f, text):
        ttk.Label(f, text=text, style="Muted.TLabel", wraplength=520, justify="left").grid(
            row=f.row, column=0, columnspan=3, sticky="w", pady=(0, 4))
        f.row += 1

    def _percent_slider(self, f, key, label, low, high):
        var = tk.DoubleVar(value=round(getattr(self.settings, key) * 100))
        shown = ttk.Label(f, width=5, style="Value.TLabel")
        ttk.Label(f, text=label).grid(row=f.row, column=0, sticky="w")
        ttk.Scale(f, from_=low, to=high, variable=var, length=220,
                  command=lambda v: shown.config(text=f"{float(v):.0f} %")).grid(row=f.row, column=1, padx=8)
        shown.grid(row=f.row, column=2, sticky="w")
        shown.config(text=f"{var.get():.0f} %")
        self.vars[key] = ("percent", var)
        f.row += 1

    def _spin(self, f, key, label, low, high, step, kind=int):
        var = tk.StringVar(value=str(getattr(self.settings, key)))
        ttk.Label(f, text=label).grid(row=f.row, column=0, sticky="w")
        ttk.Spinbox(f, from_=low, to=high, increment=step, textvariable=var, width=8).grid(
            row=f.row, column=1, sticky="w", padx=8, pady=1)
        self.vars[key] = (kind, var)
        f.row += 1

    def _check(self, f, key, label):
        var = tk.BooleanVar(value=getattr(self.settings, key))
        ttk.Checkbutton(f, text=label, variable=var).grid(row=f.row, column=0, columnspan=3, sticky="w")
        self.vars[key] = ("bool", var)
        f.row += 1

    def _build_protection(self, f):
        self._heading(f, "Detection", first=True)
        self._percent_slider(f, "visual_threshold", "Block when the image score is at least", 50, 99)
        self._percent_slider(f, "instant_threshold", "Block at once (no second look) at", 60, 99)
        self._spin(f, "required_strikes", "Checks in a row needed to block", 1, 10, 1)
        self._spin(f, "scan_interval_sec", "Seconds between scans", 0.2, 5.0, 0.1, float)
        self._spin(f, "ocr_every_n_ticks", "Check on-screen text every N scans", 1, 50, 1)

        self._heading(f, "What to do")
        self._check(f, "smart_browser_tabs", "In browsers, close just the tab (Ctrl+W)")
        self._check(f, "allow_force_kill", "Force-close apps that ignore the close request (very sure matches only)")
        self._check(f, "all_monitors", "Watch every monitor (off = main monitor only)")
        self._check(f, "show_toasts", "Show a notification when something is blocked")
        self._check(f, "skip_youtube", "Don't scan YouTube tabs")

        self._heading(f, "Never scan these programs while they are in front")
        self._note(f, "Program file names, comma separated, e.g. photoshop.exe, obs64.exe")
        exes = tk.StringVar(value=", ".join(self.settings.extra_protected_exes))
        ttk.Entry(f, textvariable=exes, width=60).grid(row=f.row, column=0, columnspan=3, sticky="we")
        self.vars["extra_protected_exes"] = ("list", exes)
        f.row += 1

        self._heading(f, "Windows")
        self.startup_var = tk.BooleanVar(value=self.c.startup_get())
        ttk.Checkbutton(f, text="Start Xclude when I sign in to Windows",
                        variable=self.startup_var).grid(row=f.row, column=0, columnspan=3, sticky="w")
        f.row += 1

    def _build_waits(self, f):
        self._heading(f, "Wait before pausing or loosening", first=True)
        self._note(f, "Pausing, quitting, removing Xclude and loosening a setting all wait this long. "
                      "Urges pass; the wait gives yours time to. Tightening is always instant, "
                      "and so is resuming.")
        wait = tk.IntVar(value=self.settings.unlock_wait_hours)
        row = ttk.Frame(f)
        row.grid(row=f.row, column=0, columnspan=3, sticky="w")
        for h in WAIT_CHOICES_HOURS:
            ttk.Radiobutton(row, text=f"{h} hours", value=h, variable=wait).pack(side="left", padx=(0, 16))
        self.vars["unlock_wait_hours"] = ("int", wait)
        f.row += 1

        self._heading(f, "Waiting now")
        self.pending_frame = ttk.Frame(f)
        self.pending_frame.grid(row=f.row, column=0, columnspan=3, sticky="we")
        f.row += 1
        self._refresh_pending()

        self._heading(f, "Planned pauses")
        self._note(f, "Plan a pause ahead, for example for a meeting or a film night. Adding one "
                      "waits like any loosening change; removing one is instant.")
        self.schedules = list(self.settings.schedules)
        self.sched_list = listbox(f, height=4, width=60)
        self.sched_list.grid(row=f.row, column=0, columnspan=3, sticky="we")
        f.row += 1
        sb = ttk.Frame(f)
        sb.grid(row=f.row, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Button(sb, text="Add...", command=self._add_schedule).pack(side="left", padx=(0, 6))
        ttk.Button(sb, text="Remove", command=self._remove_schedule).pack(side="left")
        f.row += 1
        self._refresh_schedules()

    def _build_after_close(self, f):
        self._heading(f, "After Xclude closes something", first=True)
        self._check(f, "show_after_close", "Show my note and a next step")
        self._heading(f, "A note to yourself")
        self._note(f, "Write it now, while you're calm. It's what you'll see right after a close.")
        self.note_text = text_widget(f, height=4, width=60)
        self.note_text.insert("1.0", self.settings.note_to_self)
        self.note_text.grid(row=f.row, column=0, columnspan=3, sticky="we")
        f.row += 1
        self._heading(f, "Next steps to suggest")
        self._note(f, "One per line. Xclude picks one each time.")
        self.steps_text = text_widget(f, height=6, width=60)
        self.steps_text.insert("1.0", "\n".join(self.settings.next_steps))
        self.steps_text.grid(row=f.row, column=0, columnspan=3, sticky="we")
        f.row += 1

    def _build_data(self, f):
        self._heading(f, "What Xclude keeps on this PC", first=True)
        self._note(f, "Nothing leaves your PC. The log lists each block with words shown as p***. "
                      "Screenshots are kept only if you switch that on.")
        self._check(f, "save_evidence", "Save a screenshot of each block")
        captures = os.path.join(data_dir(), "flagged_captures")
        self.data_label = ttk.Label(f, style="Muted.TLabel", justify="left")
        self.data_label.grid(row=f.row, column=0, columnspan=3, sticky="w", pady=(8, 8))
        f.row += 1
        b = ttk.Frame(f)
        b.grid(row=f.row, column=0, columnspan=3, sticky="w")
        ttk.Button(b, text="Open log folder", command=lambda: self._open(data_dir())).pack(side="left", padx=(0, 6))
        ttk.Button(b, text="Open screenshots folder", command=lambda: self._open(captures)).pack(side="left", padx=(0, 6))
        ttk.Button(b, text="Delete log and screenshots", command=self._wipe).pack(side="left")
        f.row += 1
        self._refresh_data()

    # ---------------------------------------------------------------- pieces

    def _refresh_pending(self):
        for child in self.pending_frame.winfo_children():
            child.destroy()
        rows = 0
        for kind in ("pause", "settings", "quit", "uninstall"):
            st = self.c.status(kind)
            if st == "none":
                continue
            at = self.c.ready_at(kind)
            extra = ""
            if kind == "settings":
                extra = " (" + describe_fields(self.c.payload("settings")) + ")"
            text = (f"{KIND_NAMES[kind]}{extra}: ready at {fmt_time(at)}" if st == "waiting"
                    else f"{KIND_NAMES[kind]}{extra}: ready now, until {fmt_time(at + 3600)}")
            ttk.Label(self.pending_frame, text=text, style="Wait.TLabel").grid(row=rows, column=0, sticky="w")
            if st == "ready" and kind in ("settings", "pause"):
                ttk.Button(self.pending_frame, text="Apply now" if kind == "settings" else "Pause now",
                           style="Link.TButton",
                           command=lambda k=kind: self._use(k)).grid(row=rows, column=1, padx=8)
            ttk.Button(self.pending_frame, text="Cancel", style="Link.TButton",
                       command=lambda k=kind: self._cancel(k)).grid(row=rows, column=2, padx=4)
            rows += 1
        if not rows:
            ttk.Label(self.pending_frame, text="Nothing is waiting.", style="Muted.TLabel").grid(row=0, column=0, sticky="w")

    def _use(self, kind):
        self.on_request_action(kind, "use")
        if kind == "settings":  # show the newly applied values
            self.close()
            return
        self._refresh_pending()

    def _cancel(self, kind):
        self.on_request_action(kind, "cancel")
        self._refresh_pending()

    def _refresh_schedules(self):
        self.sched_list.delete(0, "end")
        for it in self.schedules:
            self.sched_list.insert("end", describe_schedule(it))
        for it in self.c.payload("settings").get("schedules", []):
            if it not in self.schedules:
                self.sched_list.insert("end", describe_schedule(it) + "  (waiting)")
        if self.sched_list.size() == 0:
            self.sched_list.insert("end", "No planned pauses.")

    def _add_schedule(self):
        from dialogs import ScheduleDialog

        ScheduleDialog(self.window, self._schedule_added)

    def _schedule_added(self, item):
        self.schedules.append(item)
        self._refresh_schedules()

    def _remove_schedule(self):
        sel = self.sched_list.curselection()
        if sel and sel[0] < len(self.schedules):
            del self.schedules[sel[0]]
            self._refresh_schedules()

    def _refresh_data(self):
        captures = os.path.join(data_dir(), "flagged_captures")
        size = folder_size(data_dir()) / 1e6
        n = len(os.listdir(captures)) if os.path.isdir(captures) else 0
        self.data_label.config(text=f"Log: {log_path()}\nScreenshots: {captures} ({n} saved)\n"
                                    f"Total: {size:.1f} MB")

    def _open(self, path):
        os.makedirs(path, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606

    def _wipe(self):
        if messagebox.askyesno("Xclude", "Delete the log and every saved screenshot? This can't be undone.",
                               parent=self.window):
            self.wipe_data()
            self._refresh_data()

    # ---------------------------------------------------------------- save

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
                values[key] = kind(raw) if kind != "int" else int(raw)
        values["note_to_self"] = self.note_text.get("1.0", "end").strip()
        values["next_steps"] = [s.strip() for s in self.steps_text.get("1.0", "end").splitlines() if s.strip()]
        values["schedules"] = list(self.schedules)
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

    def save(self):
        try:
            new = self._collect()
        except (TypeError, ValueError):
            messagebox.showerror("Xclude", "One of the numbers isn't valid.", parent=self.window)
            return
        result = self.c.change_settings(new, start_with_windows=self.startup_var.get())
        self.on_saved(result)
        if result["waiting"]:
            messagebox.showinfo(
                "Xclude",
                "Saved. Anything tighter is on now.\n\n"
                f"Looser changes ({describe_fields(result['waiting'])}) wait until "
                f"{fmt_time(result['ready_at'])}. Xclude will let you know, and you can apply "
                "them then from the tray menu.",
                parent=self.window)
        self.close()

    def close(self):
        self.window.destroy()
        self.on_close()
