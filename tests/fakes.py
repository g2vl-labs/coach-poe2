"""Stand-ins for the scenarios that drive the whole overlay."""

import ctypes
import os
from ctypes import wintypes
from pathlib import Path

from coach_poe2.assistants import Answer, Assistant
from coach_poe2.win32 import Desktop

GENERIC_ALL = 0x10000000


def use_hidden_desktop() -> None:
    """Windows made from here on can never be seen nor take the focus from whatever is in use."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateDesktopW.restype = wintypes.HANDLE
    user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR] * 2 + [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                                              ctypes.c_void_p]  # fmt: skip
    user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
    desktop = user32.CreateDesktopW(f"coach-poe2-test-{os.getpid()}", None, None, 0, GENERIC_ALL, None)
    if not desktop or not user32.SetThreadDesktop(desktop):
        raise OSError(f"no hidden desktop: error {ctypes.get_last_error()}")


class FakeDesktop(Desktop):
    """The game window, the Alt key, the clipboard and the browser: nothing real is read or opened."""

    def __init__(self) -> None:
        self.title, self.alt, self.sequence, self.text = "Path of Exile 2", False, 1, ""
        self.opened: list[str] = []
        self.pob: Path | None = None  # no real Path of Building is ever looked for, read or started
        self.shown: list[Path] = []
        self.pob_fails = False
        self.reads = 0

    def path_of_building(self):
        return self.pob

    def show_path_of_building(self, program):
        if self.pob_fails:
            raise OSError("cannot start")
        self.shown.append(program)

    def foreground(self):
        return self.title, False

    def alt_pressed(self):
        return self.alt

    def clipboard_sequence(self):
        return self.sequence

    def read_clipboard(self):
        self.reads += 1
        return self.text

    def open_url(self, url):
        self.opened.append(url)

    def copy(self, text):
        self.text, self.sequence = text, self.sequence + 1


class FakeAssistant(Assistant):
    name = "Fake"

    def __init__(self, model: str = "", web: bool = True) -> None:
        super().__init__(model, web)
        self.prompts: list[str] = []
        self.answer = "test answer"

    def executable(self):
        return "fake"

    def _ask(self, program, prompt, timeout):
        self.prompts.append(prompt)
        return Answer(True, self.answer)
