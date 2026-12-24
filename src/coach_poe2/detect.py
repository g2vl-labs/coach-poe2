"""First run: find the game log and the character name."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .settings import SettingsStore

_GAME_LOG = Path("Path of Exile 2") / "logs" / "Client.txt"
_LEVEL_UP_RE = re.compile(r"\] : (\S+) \([^)]*\) is now level \d+")
_LOG_TAIL_BYTES = 20_000_000


def _steam_folders() -> list[Path]:
    folders = []
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            folders.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except OSError:
        pass
    if program_files := os.environ.get("PROGRAMFILES(X86)"):
        folders.append(Path(program_files) / "Steam")
    return folders


def steam_libraries(vdf_text: str) -> list[Path]:
    """Library folders listed in Steam's ``libraryfolders.vdf``."""
    return [Path(m.replace("\\\\", "\\")) for m in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', vdf_text)]


def log_candidates(steam_folders: list[Path] | None = None) -> list[Path]:
    steam = _steam_folders() if steam_folders is None else steam_folders
    libraries = []
    for folder in steam:
        libraries.append(folder)
        try:
            libraries += steam_libraries((folder / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8"))
        except OSError:
            continue
    candidates = [library / "steamapps" / "common" / _GAME_LOG for library in libraries]
    if program_files := os.environ.get("PROGRAMFILES(X86)"):
        candidates.append(Path(program_files) / "Grinding Gear Games" / _GAME_LOG)
    return list(dict.fromkeys(candidates))


def find_game_log(candidates: list[Path] | None = None) -> Path | None:
    return next((p for p in (log_candidates() if candidates is None else candidates) if p.is_file()), None)


def find_character(log_path: Path) -> str:
    """Whoever levelled up last according to the log, or "" if nobody did."""
    try:
        with open(log_path, "rb") as handle:
            handle.seek(max(0, os.path.getsize(log_path) - _LOG_TAIL_BYTES))
            names = _LEVEL_UP_RE.findall(handle.read().decode("utf-8", "replace"))
    except OSError:
        return ""
    return names[-1] if names else ""


def detect_missing(store: SettingsStore) -> None:
    """Fill in what is still unknown, without overriding what the user set."""
    settings = store.load()
    log = Path(settings.game_log) if settings.game_log else None
    if log is None or not log.is_file():
        found = find_game_log()
        if found:
            log = found
            store.update(game_log=str(found))
    if not settings.character and log is not None and (name := find_character(log)):
        store.update(character=name)
