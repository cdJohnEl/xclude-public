"""Xclude's "Dawn" look for every tkinter window, plus small shared helpers."""
import tkinter as tk
from tkinter import ttk

INK, INK_2, SURFACE = "#14100D", "#1A1511", "#221B16"
CREAM, MUTED = "#F7F1E8", "#B5A797"
AMBER, AMBER_HOVER, ON_AMBER = "#F5A524", "#F8B84E", "#2A1700"
CORAL = "#F28B6B"
FONT = ("Segoe UI", 10)
SEMIBOLD = "Segoe UI Semibold"


def apply_theme(window) -> None:
    style = ttk.Style(window)
    style.theme_use("clam")  # the only built-in theme that takes custom colours everywhere
    window.configure(background=INK)
    style.configure(".", background=INK, foreground=CREAM, font=FONT,
                    fieldbackground=SURFACE, bordercolor=SURFACE, lightcolor=SURFACE,
                    darkcolor=SURFACE, troughcolor=INK_2, focuscolor=AMBER,
                    selectbackground=AMBER, selectforeground=ON_AMBER, insertcolor=CREAM)
    style.configure("TFrame", background=INK)
    style.configure("Card.TFrame", background=SURFACE)
    style.configure("TLabel", background=INK, foreground=CREAM)
    style.configure("Card.TLabel", background=SURFACE, foreground=CREAM)
    style.configure("Title.TLabel", font=("Georgia", 18), foreground=CREAM)
    style.configure("Heading.TLabel", foreground=AMBER, font=(SEMIBOLD, 11))
    style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Value.TLabel", foreground=AMBER)
    style.configure("Wait.TLabel", foreground=AMBER, font=("Segoe UI", 9))
    style.configure("TCheckbutton", background=INK, foreground=CREAM, indicatorbackground=SURFACE,
                    indicatorforeground=AMBER)
    style.map("TCheckbutton", background=[("active", INK)],
              indicatorbackground=[("selected", SURFACE), ("active", INK_2)])
    style.configure("TRadiobutton", background=INK, foreground=CREAM, indicatorbackground=SURFACE,
                    indicatorforeground=AMBER)
    style.map("TRadiobutton", background=[("active", INK)],
              indicatorbackground=[("selected", SURFACE), ("active", INK_2)])
    style.configure("Horizontal.TScale", background=AMBER, troughcolor=SURFACE)
    style.map("Horizontal.TScale", background=[("active", AMBER_HOVER)])
    style.configure("TEntry", foreground=CREAM, fieldbackground=SURFACE, padding=4)
    style.configure("TSpinbox", foreground=CREAM, fieldbackground=SURFACE, arrowcolor=CREAM,
                    background=SURFACE, padding=3)
    style.configure("TCombobox", foreground=CREAM, fieldbackground=SURFACE, arrowcolor=CREAM,
                    background=SURFACE)
    style.configure("TButton", background=SURFACE, foreground=CREAM, padding=(12, 6),
                    borderwidth=0, focusthickness=0)
    style.map("TButton", background=[("active", INK_2), ("disabled", INK)],
              foreground=[("disabled", MUTED)])
    style.configure("Primary.TButton", background=AMBER, foreground=ON_AMBER, font=(SEMIBOLD, 10))
    style.map("Primary.TButton", background=[("active", AMBER_HOVER)])
    style.configure("Link.TButton", background=INK, foreground=AMBER, padding=(0, 2))
    style.map("Link.TButton", background=[("active", INK)], foreground=[("active", AMBER_HOVER)])
    style.configure("TNotebook", background=INK, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=INK, foreground=MUTED, padding=(14, 7),
                    borderwidth=0, font=(SEMIBOLD, 10))
    style.map("TNotebook.Tab", background=[("selected", SURFACE)],
              foreground=[("selected", AMBER)])


def text_widget(parent, height=3, width=50) -> tk.Text:
    return tk.Text(parent, height=height, width=width, wrap="word", bg=SURFACE, fg=CREAM,
                   insertbackground=CREAM, relief="flat", font=FONT, padx=8, pady=6,
                   highlightthickness=1, highlightbackground=SURFACE, highlightcolor=AMBER)


def listbox(parent, height=5, width=50) -> tk.Listbox:
    return tk.Listbox(parent, height=height, width=width, bg=SURFACE, fg=CREAM, relief="flat",
                      font=FONT, selectbackground=AMBER, selectforeground=ON_AMBER,
                      highlightthickness=0, activestyle="none")


def set_icon(window) -> None:
    try:
        from PIL import ImageTk

        from brand_icons import logo

        window._xclude_icon = ImageTk.PhotoImage(logo(32))  # keep a reference
        window.iconphoto(False, window._xclude_icon)
    except Exception:
        pass


def centre(window, y_fraction=3) -> None:
    window.update_idletasks()
    x = (window.winfo_screenwidth() - window.winfo_width()) // 2
    y = (window.winfo_screenheight() - window.winfo_height()) // y_fraction
    window.geometry(f"+{max(0, x)}+{max(0, y)}")


def new_window(root, title: str, topmost=True) -> tk.Toplevel:
    w = tk.Toplevel(root)
    w.title(title)
    w.resizable(False, False)
    if topmost:
        w.attributes("-topmost", True)
    apply_theme(w)
    set_icon(w)
    return w
