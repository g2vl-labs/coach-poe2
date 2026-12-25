"""What the overlay reacts to: new lines in the game log and new copies on the clipboard."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import item_text
from .win32 import Desktop

GAME_TITLE = "Path of Exile 2"
# Exiled Exchange 2's price key copies the item and puts its own panel in front
GAME_WINDOWS = (GAME_TITLE, "Exiled Exchange 2")

_ZONE_RE = re.compile(r'Generating level (\d+) area "([^"]+)"')


@dataclass(frozen=True)
class LevelUp:
    level: int


@dataclass(frozen=True)
class Died:
    pass


@dataclass(frozen=True)
class ZoneEntered:
    level: str
    area: str


Event = LevelUp | Died | ZoneEntered


class LogParser:
    def __init__(self, character: str) -> None:
        self.follow(character)

    def follow(self, character: str) -> None:
        # Without a configured name, level ups and deaths are not followed (never matches)
        name = re.escape(character) if character else r"(?!)"
        self.level_up = re.compile(r"\] : " + name + r" \([^)]*\) is now level (\d+)\s*$")
        self.death = re.compile(r"\] : " + name + r" has been slain\.\s*$")

    def parse(self, line: str) -> Event | None:
        if match := self.level_up.search(line):
            return LevelUp(int(match[1]))
        if self.death.search(line):
            return Died()
        if match := _ZONE_RE.search(line):
            return ZoneEntered(match[1], match[2])
        return None

    def highest_level(self, path: Path, tail_bytes: int = 8_000_000) -> int:
        """The highest level of the character in the last part of the log."""
        highest = 0
        with open(path, "rb") as handle:
            handle.seek(max(0, os.path.getsize(path) - tail_bytes))
            for line in handle.read().decode("utf-8", "replace").splitlines():
                if match := self.level_up.search(line):
                    highest = max(highest, int(match[1]))
        return highest


class LogTail:
    """Reads only what is new in Client.txt."""

    def __init__(self, path: Path, parser: LogParser) -> None:
        self.path = path
        self.parser = parser
        self._position = os.path.getsize(path)
        self._partial = b""

    def poll(self) -> list[Event]:
        size = os.path.getsize(self.path)
        if size < self._position:  # the game started a new file
            self._position, self._partial = 0, b""
        if size == self._position:
            return []
        with open(self.path, "rb") as handle:
            handle.seek(self._position)
            data = handle.read()
        self._position += len(data)
        *lines, self._partial = (self._partial + data).split(b"\n")
        events = (self.parser.parse(line.decode("utf-8", "replace")) for line in lines)
        return [event for event in events if event]


class ClipboardWatcher:
    """One read per thing the player copies, and only while the game is in front."""

    def __init__(self, desktop: Desktop, settle_s: float = 0.05) -> None:
        self.desktop = desktop
        self.settle_s = settle_s
        self._sequence = desktop.clipboard_sequence()

    def poll(self, wanted: Callable[[str], bool] | None = None) -> str | None:
        """What the player just copied that concerns the coach, if anything.

        Normally only items, and only while the game is in front. ``wanted`` is passed while the player
        was asked to copy something else (a build code): then the copy is looked at wherever it was
        made, and returned only if ``wanted`` accepts it.
        """
        sequence = self.desktop.clipboard_sequence()
        if sequence == self._sequence:
            return None
        self._sequence = sequence
        in_game = self.desktop.foreground()[0] in GAME_WINDOWS
        if not in_game and wanted is None:
            return None
        time.sleep(self.settle_s)
        raw = self.desktop.read_clipboard()
        self._sequence = self.desktop.clipboard_sequence()
        if wanted and wanted(raw):
            return raw
        if not in_game:
            return None
        text = item_text.clean(raw)
        return text if item_text.is_relevant(text) else None


def should_show(title: str, is_own_window: bool, hidden_by_user: bool, summoned_until: float, now: float) -> bool:
    """Visible only over the game (or the price panel), or for a moment when summoned."""
    return not hidden_by_user and (title in GAME_WINDOWS or is_own_window or now < summoned_until)
