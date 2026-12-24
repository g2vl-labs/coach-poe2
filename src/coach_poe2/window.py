"""The overlay window: a small card without a title bar, always on top."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from . import strings

BACKGROUND, PANEL, TEXT, GREY, GOLD = "#14110f", "#211c18", "#e8e0d4", "#9a8f80", "#d9a441"
GREEN, BLUE, AMBER, RED = "#5fbf6a", "#6aa7e0", "#e0b04a", "#d9604f"
_BUTTON = "#3a3028"
_ACTION_BUTTON = "#4a3a20"
WIDTH = 400

Button = tuple[str, Callable[[], None]]


@dataclass(frozen=True)
class Actions:
    close: Callable[[], None]
    moved: Callable[[], None]
    ask: Callable[[], None]
    language: Callable[[str], None]  # the player picked one
    buttons: Callable[[], Sequence[Button]]  # the fixed row at the bottom, in the language in use


class OverlayWindow:
    def __init__(self, actions: Actions, alt_pressed: Callable[[], bool]) -> None:
        self.actions = actions
        self.alt_pressed = alt_pressed
        self._grab: tuple[int, int] | None = None
        self._alt_drag = False

        root = self.root = tk.Tk()
        root.withdraw()  # nothing shows until it has its place
        root.title(strings.WINDOW_TITLE)
        root.overrideredirect(True)
        root.attributes("-topmost", True, "-alpha", 0.93)
        root.configure(bg=GOLD)
        frame = tk.Frame(root, bg=BACKGROUND)
        frame.pack(padx=1, pady=1, fill="both", expand=True)
        self._build_header(frame)
        # With Alt held it can be dragged from anywhere, buttons included
        root.bind_all("<Button-1>", self._alt_grab)
        root.bind_all("<B1-Motion>", self._alt_move)
        root.bind_all("<ButtonRelease-1>", self._alt_release)
        self._build_body(frame)

    # --- layout -------------------------------------------------------------
    def _build_header(self, parent: tk.Frame) -> None:
        header = tk.Frame(parent, bg=PANEL, cursor="fleur")
        header.pack(fill="x")
        self.header = tk.Label(
            header, text=strings.HEADER, bg=PANEL, fg=GOLD, font=("Segoe UI", 11, "bold"), anchor="w", padx=8, pady=4
        )
        self.header.pack(side="left", fill="x", expand=True)
        self._button(header, "✕", self.actions.close, PANEL).pack(side="right")
        self.fold_button = self._button(header, "–", self.toggle_folded, PANEL)
        self.fold_button.pack(side="right")
        for widget in (header, self.header):
            widget.bind("<Button-1>", self._take)
            widget.bind("<B1-Motion>", self._move)
            widget.bind("<ButtonRelease-1>", lambda _: self.actions.moved())

    def _build_body(self, parent: tk.Frame) -> None:
        body = self.body = tk.Frame(parent, bg=BACKGROUND)
        body.pack(fill="both", expand=True)
        self.verdict = tk.Label(body, bg=BACKGROUND, font=("Segoe UI", 17, "bold"), anchor="w", padx=10)
        self.verdict.pack(fill="x", pady=(6, 0))
        self.text = tk.Label(
            body, bg=BACKGROUND, fg=TEXT, font=("Segoe UI", 11), justify="left", anchor="nw",
            wraplength=370, padx=10, pady=4,
        )  # fmt: skip
        self.text.pack(fill="x")
        self.credit = tk.Label(body, bg=BACKGROUND, fg=GREY, font=("Segoe UI", 8), anchor="e", padx=10)
        self.row = tk.Frame(body, bg=BACKGROUND)
        self.row.pack(fill="x", padx=8)
        self.toolbar = tk.Frame(body, bg=BACKGROUND)
        self.toolbar.pack(fill="x", padx=8, pady=(6, 2))
        ask = tk.Frame(body, bg=BACKGROUND)
        ask.pack(fill="x", padx=10, pady=(4, 8))
        self.entry = tk.Entry(ask, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat", font=("Segoe UI", 11))
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.entry.bind("<Return>", lambda _: self.actions.ask())
        self.entry.bind("<Button-1>", lambda _: self.entry.focus_force())
        self.ask_button = self._button(ask, strings.BUTTON_ASK, self.actions.ask)
        self.ask_button.pack(side="left", padx=(4, 0))
        self.translate()

    def translate(self) -> None:
        """Write the fixed buttons in the language in use."""
        self.ask_button.config(text=strings.BUTTON_ASK)
        for child in self.toolbar.winfo_children():
            child.destroy()
        for label, command in self.actions.buttons():
            self._button(self.toolbar, label, command).pack(side="left", padx=2)
        for code in reversed(strings.LANGUAGES):
            choice = self._button(self.toolbar, code.upper(), lambda code=code: self.actions.language(code), BACKGROUND)
            choice.config(fg=GOLD if code == strings.language() else GREY, font=("Segoe UI", 9, "bold"), padx=4)
            choice.pack(side="right")

    def _button(self, parent: tk.Misc, label: str, command: Callable[[], None], colour: str = _BUTTON) -> tk.Label:
        button = tk.Label(parent, text=label, bg=colour, fg=TEXT, font=("Segoe UI", 10), padx=9, pady=4, cursor="hand2")
        button.bind("<Button-1>", lambda _: None if self.alt_pressed() else command())
        return button

    # --- moving -------------------------------------------------------------
    def _take(self, event: tk.Event) -> None:
        self._grab = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _move(self, event: tk.Event) -> None:
        if self._grab:
            self.root.geometry(f"+{event.x_root - self._grab[0]}+{event.y_root - self._grab[1]}")

    def _alt_grab(self, event: tk.Event) -> None:
        self._alt_drag = self.alt_pressed()
        if self._alt_drag:
            self._take(event)

    def _alt_move(self, event: tk.Event) -> None:
        if self._alt_drag:
            self._move(event)

    def _alt_release(self, _event: tk.Event) -> None:
        if self._alt_drag:
            self._alt_drag = False
            self.actions.moved()

    def place(self, x: int | None, y: int | None) -> None:
        """Initial position, kept inside the screen."""
        self.root.update_idletasks()
        screen_width, screen_height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = screen_width - 420 if x is None else max(0, min(x, screen_width - 100))
        y = 330 if y is None else max(0, min(y, screen_height - 60))
        self.root.geometry(f"{WIDTH}x{self.root.winfo_reqheight()}+{x}+{y}")

    @property
    def position(self) -> tuple[int, int]:
        return self.root.winfo_x(), self.root.winfo_y()

    # --- content ------------------------------------------------------------
    @property
    def folded(self) -> bool:
        return not self.body.winfo_manager()

    def toggle_folded(self) -> None:
        self.fold(not self.folded)

    def fold(self, folded: bool) -> None:
        if folded and not self.folded:
            self.body.pack_forget()
        elif not folded and self.folded:
            self.body.pack(fill="both", expand=True)
        self.fold_button.config(text="+" if folded else "–")
        self.root.update_idletasks()
        self.root.geometry(f"{WIDTH}x{self.root.winfo_reqheight()}")

    def show(
        self,
        title: str,
        lines: Sequence[str],
        colour: str = GOLD,
        buttons: Sequence[Button] = (),
        credit: str = "",
    ) -> None:
        self.verdict.config(text=title, fg=colour)
        self.text.config(text="\n".join(lines))
        self.credit.config(text=credit)
        if credit:
            self.credit.pack(fill="x", after=self.text)
        else:
            self.credit.pack_forget()
        for child in self.row.winfo_children():
            child.destroy()
        for label, command in buttons:
            self._button(self.row, label, command, _ACTION_BUTTON).pack(side="left", padx=2, pady=2)
        if not buttons:
            self.row.config(height=1)  # Tk keeps the old height when a frame is emptied
        self.fold(False)
