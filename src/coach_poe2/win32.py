"""The few Windows calls the overlay needs. Nothing here touches the game."""

from __future__ import annotations

import contextlib
import ctypes
import msvcrt
import os
import subprocess
import sys
import time
import webbrowser
from collections.abc import Iterator
from ctypes import wintypes
from pathlib import Path

from ._vendor.path_of_assistant.pob_engine import find_pob2_install

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.GetClipboardData.argtypes = [wintypes.UINT]
_user32.GetClipboardData.restype = wintypes.HANDLE
_kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
_kernel32.GetStdHandle.restype = wintypes.HANDLE
_kernel32.SetDllDirectoryW.argtypes = [wintypes.LPCWSTR]

_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_WindowCallback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_WindowCallback, wintypes.LPARAM]
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
]  # fmt: skip

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SW_RESTORE = 9
_CF_UNICODETEXT = 13
_VK_MENU = 0x12
_ERROR_ALREADY_EXISTS = 183
_INVALID_HANDLE = wintypes.HANDLE(-1).value


class Desktop:
    """What the app reads from the desktop. Tests replace it so they never see the real one."""

    def foreground(self) -> tuple[str, bool]:
        """Title of the window in front, and whether it belongs to this process."""
        window = _user32.GetForegroundWindow()
        title = ctypes.create_unicode_buffer(256)
        process = wintypes.DWORD()
        if window:
            _user32.GetWindowTextW(window, title, 256)
            _user32.GetWindowThreadProcessId(window, ctypes.byref(process))
        return title.value.strip(), process.value == os.getpid()

    def alt_pressed(self) -> bool:
        """Only looked at while the mouse is being used on the overlay itself."""
        return bool(_user32.GetAsyncKeyState(_VK_MENU) & 0x8000)

    def clipboard_sequence(self) -> int:
        return _user32.GetClipboardSequenceNumber()

    def read_clipboard(self) -> str:
        for _ in range(5):
            if _user32.OpenClipboard(None):
                try:
                    handle = _user32.GetClipboardData(_CF_UNICODETEXT)
                    pointer = _kernel32.GlobalLock(handle) if handle else None
                    if not pointer:
                        return ""
                    try:
                        return ctypes.wstring_at(pointer).replace("\r\n", "\n")
                    finally:
                        _kernel32.GlobalUnlock(handle)
                finally:
                    _user32.CloseClipboard()
            time.sleep(0.03)
        return ""

    def open_url(self, url: str) -> None:
        webbrowser.open(url)

    def path_of_building(self) -> Path | None:
        """Where Path of Building 2 is installed."""
        return find_pob2_install()

    def show_path_of_building(self, program: Path) -> None:
        """Bring its window to the front, or start it. Nothing is ever typed or clicked in it."""
        if window := _window_of(program):
            if _user32.IsIconic(window):
                _user32.ShowWindow(window, _SW_RESTORE)
            _user32.SetForegroundWindow(window)
            return
        # Not in a job: it stays open when the coach closes
        with system_dll_search():
            subprocess.Popen(
                [str(program)], cwd=program.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )  # fmt: skip


def _image_of(process_id: int) -> str:
    handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, process_id)
    if not handle:
        return ""
    try:
        path = ctypes.create_unicode_buffer(1024)
        length = wintypes.DWORD(len(path))
        return path.value if _kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)) else ""
    finally:
        _kernel32.CloseHandle(handle)


def _window_of(program: Path) -> int:
    """A visible window of a running copy of ``program``, or 0."""
    wanted = os.path.normcase(program)
    found = []

    @_WindowCallback
    def look(window: int, _: int) -> bool:
        process = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(window, ctypes.byref(process))
        if _user32.IsWindowVisible(window) and os.path.normcase(_image_of(process.value)) == wanted:
            found.append(window)
        return not found  # stop at the first one

    _user32.EnumWindows(look, 0)
    return found[0] if found else 0


def enable_dpi_awareness() -> None:
    with contextlib.suppress(OSError, AttributeError):
        ctypes.windll.shcore.SetProcessDpiAwareness(1)


def claim_single_instance(name: str) -> bool:
    """False when another process already holds the named mutex. The handle lives with the process."""
    _kernel32.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != _ERROR_ALREADY_EXISTS


def attach_std_streams() -> None:
    """UTF-8 pipes for the helper processes, also when a windowed executable starts without streams."""
    for name, standard_id, mode in (("stdin", -10, "r"), ("stdout", -11, "w"), ("stderr", -12, "w")):
        if (stream := getattr(sys, name)) is not None:
            stream.reconfigure(encoding="utf-8", errors="replace")
            continue
        handle = _kernel32.GetStdHandle(wintypes.DWORD(standard_id))
        target: str | int = os.devnull
        if handle and handle != _INVALID_HANDLE:
            with contextlib.suppress(OSError):
                target = msvcrt.open_osfhandle(handle, os.O_RDONLY if mode == "r" else 0)
        setattr(sys, name, open(target, mode, encoding="utf-8", errors="replace"))  # noqa: SIM115 - lives on


@contextlib.contextmanager
def system_dll_search() -> Iterator[None]:
    """Start other programs without the DLL folder a frozen application adds."""
    if not getattr(sys, "frozen", False):
        yield
        return
    _kernel32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        _kernel32.SetDllDirectoryW(sys._MEIPASS)  # type: ignore[attr-defined]
