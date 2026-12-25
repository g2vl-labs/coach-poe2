"""Where the user's data lives and what can be configured."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from . import strings
from .files import read_json, write_text

HOME_VARIABLE = "COACH_POE2_HOME"
DEFAULT_LEAGUE = "Conquerors of Wraeclast"
ASSISTANT_CHOICES = ("auto", "claude", "codex", "off")


def home_dir() -> Path:
    override = os.environ.get(HOME_VARIABLE, "").strip()
    if override:
        return Path(override)
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "CoachPoE2"


def instance_suffix() -> str:
    """Keeps a copy that uses its own data folder apart from the installed one."""
    override = os.environ.get(HOME_VARIABLE, "").strip()
    return "_" + hashlib.sha1(override.lower().encode("utf-8")).hexdigest()[:8] if override else ""


@dataclass
class Settings:
    build_dir: str = ""
    game_log: str = ""
    character: str = ""
    assistant: str = "auto"  # "auto", "claude", "codex" or "off"
    model: str = ""  # empty: the assistant's own default
    league: str = DEFAULT_LEAGUE
    language: str = strings.DEFAULT_LANGUAGE  # "en" or "es"
    web_search: bool = True  # whether the assistant may look things up
    window_position: list[int] | None = None
    auto_day: str = ""
    auto_count: int = 0


def _assistant_choice(data: dict[str, Any] | None) -> tuple[str, str]:
    """(choice, why it had to be turned off). In doubt nothing is sent anywhere, so the answer is "off"."""
    if data is None:
        return "off", strings.SETTINGS_UNREADABLE
    value = data.get("assistant", Settings.assistant)
    choice = value.strip().lower() if isinstance(value, str) else ""
    if choice in ASSISTANT_CHOICES:
        return choice, ""
    return "off", strings.ASSISTANT_UNKNOWN.format(value=json.dumps(value, ensure_ascii=False)[:40])


def _valid(name: str, value: Any) -> bool:
    if name == "window_position":
        return isinstance(value, list) and len(value) == 2 and all(isinstance(v, int) for v in value)
    if name == "web_search":
        return isinstance(value, bool)
    if name == "auto_count":
        return isinstance(value, int)
    return isinstance(value, str)


class SettingsStore:
    def __init__(self, home: Path | None = None) -> None:
        self.home = home or home_dir()
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home / "settings.json"
        self.notes_path = self.home / "notes.md"
        self.log_path = self.home / "coach.log"
        self.faults_path = self.home / "faults.log"
        self.passives_path = self.home / "passives.json"
        self._unsaved: dict[str, Any] = {}  # changes that a file we cannot read must not receive

    def _read(self) -> dict[str, Any] | None:
        """What the file holds: {} if there is none, None if it is there but cannot be used."""
        data = read_json(self.path)
        if isinstance(data, dict):
            return data
        return None if self.path.exists() else {}

    def assistant_choice(self) -> tuple[str, str]:
        """The ``assistant`` setting as it is on disk now, and the problem with it if there is one."""
        return _assistant_choice(self._read())

    def load(self) -> Settings:
        data = self._read()
        values = {**self._unsaved, **(data or {})}
        names = {field.name for field in fields(Settings)}
        settings = Settings(**{k: v for k, v in values.items() if k in names and _valid(k, v)})
        settings.assistant = _assistant_choice(None if data is None else values)[0]
        settings.web_search = values.get("web_search", True) is True  # anything odd means do not search
        return settings

    def update(self, **changes: Any) -> Settings:
        """Change some keys and keep whatever else the user wrote in the file.

        A file that cannot be read is left exactly as it is; the changes live until the program closes.
        """
        data = self._read()
        if data is None:
            self._unsaved.update(changes)
            return self.load()
        defaults = {} if self.path.exists() else asdict(Settings())
        merged = {**defaults, **self._unsaved, **data, **changes}  # what the user wrote wins over what was waiting
        write_text(self.path, json.dumps(merged, ensure_ascii=False, indent=2) + "\n")
        self._unsaved.clear()
        return self.load()

    def build_dir(self) -> Path:
        configured = self.load().build_dir
        return Path(configured) if configured else self.home / "build"
