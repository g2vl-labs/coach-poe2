"""Icon next to the clock. Click: show the overlay. Right click: menu."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from pathlib import Path

import win32api
import win32con
import win32gui

from . import APP_NAME, strings

_NOTIFY = win32con.WM_USER + 20
_SHOW = win32con.WM_USER + 21
_MENU_SHOW = 1
_MENU_QUIT = 2


def wake(class_name: str) -> None:
    """Ask the copy that is already running to show itself."""
    window = 0
    with contextlib.suppress(win32gui.error):
        window = win32gui.FindWindow(class_name, None)
    if window:
        win32gui.PostMessage(window, _SHOW, 0, 0)


def _load_icon(path: Path | None) -> int:
    if path and path.is_file():
        size = win32api.GetSystemMetrics(win32con.SM_CXSMICON)
        with contextlib.suppress(win32gui.error):
            return win32gui.LoadImage(0, str(path), win32con.IMAGE_ICON, size, size, win32con.LR_LOADFROMFILE)
    return win32gui.LoadIcon(0, win32con.IDI_INFORMATION)


class Tray:
    """Lives in the window thread: tkinter already dispatches the Windows messages."""

    def __init__(
        self,
        on_show: Callable[[], None],
        on_quit: Callable[[], None],
        class_name: str,
        icon_path: Path | None = None,
        visible: bool = True,
    ) -> None:
        self._on_show = on_show
        self._on_quit = on_quit
        self._class_name = class_name
        self._visible = visible
        window_class = win32gui.WNDCLASS()
        window_class.hInstance = win32api.GetModuleHandle(None)
        window_class.lpszClassName = class_name
        restarted = win32gui.RegisterWindowMessage("TaskbarCreated")  # explorer restarted: add it again
        window_class.lpfnWndProc = {
            _NOTIFY: self._on_notify,
            _SHOW: self._on_wake,
            win32con.WM_COMMAND: self._on_menu,
            restarted: self._add_icon,
        }
        atom = win32gui.RegisterClass(window_class)
        self._instance = window_class.hInstance
        self._window = win32gui.CreateWindow(atom, APP_NAME, 0, 0, 0, 0, 0, 0, 0, self._instance, None)
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        self._data = (self._window, 0, flags, _NOTIFY, _load_icon(icon_path), APP_NAME)
        self._add_icon()

    def _add_icon(self, *_: int) -> int:
        if self._visible:
            with contextlib.suppress(win32gui.error):
                win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, self._data)
        return 0

    def _on_wake(self, *_: int) -> int:
        self._on_show()
        return 0

    def _on_notify(self, _window: int, _message: int, _wparam: int, lparam: int) -> int:
        if lparam == win32con.WM_LBUTTONUP:
            self._on_show()
        elif lparam == win32con.WM_RBUTTONUP:
            menu = win32gui.CreatePopupMenu()
            win32gui.AppendMenu(menu, win32con.MF_STRING, _MENU_SHOW, strings.TRAY_SHOW)
            win32gui.AppendMenu(menu, win32con.MF_STRING, _MENU_QUIT, strings.TRAY_QUIT)
            x, y = win32gui.GetCursorPos()
            win32gui.SetForegroundWindow(self._window)
            win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN, x, y, 0, self._window, None)
            win32gui.PostMessage(self._window, win32con.WM_NULL, 0, 0)
        return 0

    def _on_menu(self, _window: int, _message: int, wparam: int, _lparam: int) -> int:
        (self._on_show if win32api.LOWORD(wparam) == _MENU_SHOW else self._on_quit)()
        return 0

    def remove(self) -> None:
        with contextlib.suppress(win32gui.error):
            if self._visible:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, self._data)
        with contextlib.suppress(win32gui.error):
            win32gui.DestroyWindow(self._window)
            win32gui.UnregisterClass(self._class_name, self._instance)
