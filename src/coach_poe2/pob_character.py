"""The character Path of Building 2 downloads from GGG, signed in as the player. Read only.

PoB2 writes the body of every answer from GGG's API to one file in its own folder, so a single
import click there also tells the coach what the character is like now. The file is never written,
and what is not the player's character (the account's character list) is ignored and never logged.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

RESPONSE_FILE = "poe_api_response.json"
PROGRAM = "Path of Building-PoE2.exe"
_MAX_BYTES = 16_000_000


@dataclass(frozen=True)
class Character:
    name: str
    level: int
    response: str = field(repr=False)  # the file's text, which is what PoB2 converts

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.response.encode("utf-8")).hexdigest()


def _character(data: object, response: str) -> Character | None:
    """A whole character, or None for anything else (the list of characters, an error answer)."""
    found = data.get("character") if isinstance(data, dict) else None
    if not isinstance(found, dict):
        return None
    name, level = found.get("name"), found.get("level")
    whole = all(key in found for key in ("class", "equipment", "skills", "passives"))
    if not (whole and isinstance(name, str) and name and isinstance(level, int)):
        return None
    return Character(name, level, response)


class CharacterWatcher:
    """Reports the character each time PoB2 downloads one."""

    def __init__(self, path: Path | None, loaded_at: float | None = None) -> None:
        """A file older than ``loaded_at`` (when the current build was saved) is not news."""
        self.path = path
        self._seen: tuple[int, int] | None = None
        if loaded_at is not None and (stamp := self._stamp()) and stamp[0] / 1e9 <= loaded_at:
            self._seen = stamp

    def _stamp(self) -> tuple[int, int] | None:
        if self.path is None:
            return None
        try:
            status = self.path.stat()
        except OSError:
            return None
        return status.st_mtime_ns, status.st_size

    def current(self) -> Character | None:
        """The character in the file now, new or not."""
        if (stamp := self._stamp()) is None or stamp[1] > _MAX_BYTES:
            return None
        try:
            response = self.path.read_text(encoding="utf-8")  # type: ignore[union-attr]
            return _character(json.loads(response), response)
        except (OSError, ValueError, RecursionError):
            return None

    def poll(self) -> Character | None:
        stamp = self._stamp()
        if stamp is None or stamp == self._seen or stamp[1] > _MAX_BYTES:
            return None
        try:
            response = self.path.read_text(encoding="utf-8")  # type: ignore[union-attr]
            data = json.loads(response)
        except (OSError, ValueError, RecursionError):
            return None  # half written: try again
        self._seen = stamp
        return _character(data, response)
