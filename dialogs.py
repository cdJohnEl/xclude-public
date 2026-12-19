"""Small Xclude windows: first-run welcome, the card after a close, planned-pause editor."""
import random
import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk

from app_settings import DEFAULT_NEXT_STEPS, WAIT_CHOICES_HOURS
from commitment import MAX_SCHEDULE_HOURS, WRONG_CLOSE_MIN, clean_schedules
from ui_theme import AMBER, CREAM, MUTED, SURFACE, centre, new_window, text_widget

DEFAULT_NOTE = "You decided to do this for a reason. This feeling will pass."


class WelcomeWindow:
    """First start: pick the wait, write a note to yourself, choose next steps."""

    def __init__(self, root, settings, on_done):
        self.on_done = on_done
        self.settings = settings
        w = self.window = new_window(root, "Welcome to Xclude")
        w.protocol("WM_DELETE_WINDOW", self.finish)
        f = ttk.Frame(w, padding=24)
        f.grid()
        r = 0
        ttk.Label(f, text="Welcome to Xclude", style="Title.TLabel").grid(row=r, column=0, sticky="w"); r += 1
        ttk.Label(f, text="Three quick choices, made now while you're calm.", style="Muted.TLabel").grid(
            row=r, column=0, sticky="w", pady=(2, 14)); r += 1

        ttk.Label(f, text="1. How long should a pause wait?", style="Heading.TLabel").grid(row=r, column=0, sticky="w"); r += 1
        ttk.Label(f, text="Pausing, quitting, removing Xclude or loosening a setting will wait this long.\n"
                          "Tightening is always instant. You can make the wait longer at any time.",
                  style="Muted.TLabel", justify="left").grid(row=r, column=0, sticky="w"); r += 1
        self.wait = tk.IntVar(value=settings.unlock_wait_hours)
        row = ttk.Frame(f)
        row.grid(row=r, column=0, sticky="w", pady=(6, 14)); r += 1
        for h in WAIT_CHOICES_HOURS:
            ttk.Radiobutton(row, text=f"{h} hours", value=h, variable=self.wait).pack(side="left", padx=(0, 18))

        ttk.Label(f, text="2. A note to yourself", style="Heading.TLabel").grid(row=r, column=0, sticky="w"); r += 1
        ttk.Label(f, text="You'll see it right after Xclude closes something. Why does this matter to you?",
                  style="Muted.TLabel").grid(row=r, column=0, sticky="w"); r += 1
        self.note = text_widget(f, height=4, width=58)
        self.note.insert("1.0", settings.note_to_self)
        self.note.grid(row=r, column=0, sticky="we", pady=(6, 14)); r += 1

        ttk.Label(f, text="3. Next steps Xclude can suggest", style="Heading.TLabel").grid(row=r, column=0, sticky="w"); r += 1
        self.step_vars = []
        grid = ttk.Frame(f)
        grid.grid(row=r, column=0, sticky="w", pady=(4, 4)); r += 1
        chosen = set(settings.next_steps)
        for i, step in enumerate(DEFAULT_NEXT_STEPS):
            v = tk.BooleanVar(value=step in chosen)
            ttk.Checkbutton(grid, text=step, variable=v).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 18))
            self.step_vars.append((step, v))
        self.own_step = tk.StringVar(value=", ".join(s for s in settings.next_steps if s not in DEFAULT_NEXT_STEPS))
        ttk.Label(f, text="Your own (comma separated):", style="Muted.TLabel").grid(row=r, column=0, sticky="w", pady=(6, 2)); r += 1
        ttk.Entry(f, textvariable=self.own_step, width=58).grid(row=r, column=0, sticky="we"); r += 1

        ttk.Button(f, text="Start Xclude", style="Primary.TButton", command=self.finish).grid(
            row=r, column=0, sticky="e", pady=(18, 0))
        centre(w, 4)
        w.focus_force()

    def finish(self):
        steps = [s for s, v in self.step_vars if v.get()]
        steps += [s.strip() for s in self.own_step.get().split(",") if s.strip()]
        self.window.destroy()
        self.on_done(wait_hours=self.wait.get(), note=self.note.get("1.0", "end").strip(),
                     steps=steps or list(DEFAULT_NEXT_STEPS))


class AfterCloseCard:
    """Shown after a close: the user's own note and one next step.
    Non-browser programs get a "closed by mistake" button (a 30-minute pass)."""

    def __init__(self, root, settings, event, passes_left, on_wrong_close, on_close):
        self.on_close = on_close
        w = self.window = new_window(root, "Xclude")
        w.protocol("WM_DELETE_WINDOW", self.close)
        f = ttk.Frame(w, padding=0, style="Card.TFrame")
        f.grid()
        bar = tk.Frame(f, bg=AMBER, height=4)
        bar.grid(row=0, column=0, sticky="we")
        body = ttk.Frame(f, padding=22, style="Card.TFrame")
        body.grid(row=1, column=0)
        ttk.Label(body, text="Xclude stepped in.", style="CardMuted.TLabel").grid(row=0, column=0, sticky="w")
        note = settings.note_to_self.strip() or DEFAULT_NOTE
        tk.Label(body, text=note, bg=SURFACE, fg=CREAM, font=("Georgia", 15), wraplength=420,
                 justify="left").grid(row=1, column=0, sticky="w", pady=(8, 14))
        step = random.choice(settings.next_steps or list(DEFAULT_NEXT_STEPS))
        tk.Label(body, text="One next step", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w")
        tk.Label(body, text=step, bg=SURFACE, fg=AMBER, font=("Segoe UI Semibold", 12)).grid(row=3, column=0, sticky="w")

        buttons = ttk.Frame(body, style="Card.TFrame")
        buttons.grid(row=4, column=0, sticky="we", pady=(18, 0))
        exe = event.get("exe") or ""
        if event.get("acted") and exe and not event.get("browser"):
            if passes_left > 0:
                self.mistake = ttk.Button(
                    buttons, text=f"Closed by mistake? Allow {exe} for {WRONG_CLOSE_MIN} min ({passes_left} left today)",
                    command=lambda: self._mistake(on_wrong_close, exe))
                self.mistake.pack(side="left")
            else:
                ttk.Label(buttons, text="Both wrong-close passes are used today.",
                          style="CardMuted.TLabel").pack(side="left")
        ttk.Button(buttons, text="I'm okay", style="Primary.TButton", command=self.close).pack(side="right", padx=(12, 0))
        centre(w, 3)
        w.lift()
        w.focus_force()

    def _mistake(self, on_wrong_close, exe):
        ok, msg = on_wrong_close(exe)
        (messagebox.showinfo if ok else messagebox.showwarning)("Xclude", msg, parent=self.window)
        if ok:
            self.close()

    def close(self):
        try:
            self.window.destroy()
        finally:
            self.on_close()


class ScheduleDialog:
    """Adds one planned pause (weekly days, or a single date)."""

    DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    def __init__(self, parent, on_add):
        self.on_add = on_add
        w = self.window = new_window(parent, "Plan a pause")
        w.transient(parent)
        f = ttk.Frame(w, padding=20)
        f.grid()
        ttk.Label(f, text="Name").grid(row=0, column=0, sticky="w")
        self.label = tk.StringVar(value="Meeting")
        ttk.Entry(f, textvariable=self.label, width=30).grid(row=0, column=1, columnspan=4, sticky="w", pady=3)

        self.mode = tk.StringVar(value="weekly")
        ttk.Radiobutton(f, text="Every week on", value="weekly", variable=self.mode).grid(row=1, column=0, sticky="w", pady=(8, 0))
        days = ttk.Frame(f)
        days.grid(row=2, column=0, columnspan=5, sticky="w", padx=(20, 0))
        self.day_vars = []
        for i, d in enumerate(self.DAYS):
            v = tk.BooleanVar(value=i < 5)
            ttk.Checkbutton(days, text=d, variable=v).pack(side="left", padx=(0, 6))
            self.day_vars.append(v)
        ttk.Radiobutton(f, text="Once, on (YYYY-MM-DD)", value="once", variable=self.mode).grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.date = tk.StringVar(value=date.today().isoformat())
        ttk.Entry(f, textvariable=self.date, width=12).grid(row=3, column=1, sticky="w", pady=(8, 0))

        ttk.Label(f, text="From").grid(row=4, column=0, sticky="w", pady=(10, 0))
        self.start = tk.StringVar(value="14:00")
        ttk.Entry(f, textvariable=self.start, width=7).grid(row=4, column=1, sticky="w", pady=(10, 0))
        ttk.Label(f, text="to").grid(row=4, column=2, sticky="w", pady=(10, 0))
        self.end = tk.StringVar(value="15:00")
        ttk.Entry(f, textvariable=self.end, width=7).grid(row=4, column=3, sticky="w", pady=(10, 0))
        ttk.Label(f, text=f"Same day, 24-hour time, up to {MAX_SCHEDULE_HOURS} hours.",
                  style="Muted.TLabel").grid(row=5, column=0, columnspan=5, sticky="w", pady=(4, 0))

        b = ttk.Frame(f)
        b.grid(row=6, column=0, columnspan=5, sticky="e", pady=(16, 0))
        ttk.Button(b, text="Cancel", command=w.destroy).pack(side="left", padx=4)
        ttk.Button(b, text="Add", style="Primary.TButton", command=self.add).pack(side="left", padx=4)
        centre(w)
        w.grab_set()

    def add(self):
        item = {"label": self.label.get(), "start": self.start.get(), "end": self.end.get()}
        if self.mode.get() == "once":
            item["date"] = self.date.get().strip()
        else:
            item["days"] = [i for i, v in enumerate(self.day_vars) if v.get()]
        cleaned = clean_schedules([item])
        if not cleaned:
            messagebox.showerror("Xclude", "Check the day or date and the times: the end must be later "
                                           f"the same day, and no more than {MAX_SCHEDULE_HOURS} hours after "
                                           "the start.", parent=self.window)
            return
        self.window.destroy()
        self.on_add(cleaned[0])
